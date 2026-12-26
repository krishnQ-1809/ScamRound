"""ชุดทดสอบว่า AI ตอบตรงกับที่ผู้เล่นพูด หรือท่องบท

ผู้เล่นพูด 9 แบบ กับคนโทร 5 บท รวม 45 คำตอบ ตรวจสองทาง
1. โค้ด: คำตอบถูกตัวกรองทิ้งไหม ลอกประโยคในใบบทมาไหม พูดซ้ำกับเมื่อกี้ไหม
2. AI อีกรุ่นเป็นกรรมการ: ตอบเข้ากับสิ่งที่เพิ่งพูดไหม
โควตาฟรีของรุ่นที่เกมใช้คือ 500 คำขอต่อวัน และเว็บจริงใช้คีย์เดียวกัน ครบชุดหนึ่งรอบใช้ราว 50 จึงไม่ควรเกินวันละ 2-3 รอบ
กรรมการต้องตรวจข้อสอบที่คนเฉลยไว้แล้ว (anchors) ปนไปด้วยทุกครั้ง จะได้รู้ว่าเชื่อกรรมการได้แค่ไหน

uv run --env-file .env python -X utf8 -m eval.check_ai               ครบชุด ราว 4 นาที เพราะแบบฟรีจำกัดต่อนาที
uv run --env-file .env python -X utf8 -m eval.check_ai --quick       12 คำตอบ ราว 1 นาที
"""

import argparse
import json
import logging
import os
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from difflib import SequenceMatcher
from pathlib import Path

import httpx
from pydantic import BaseModel

from app import gemini, officer
from app.games import ORDERS, PERSONAS, SCRIPTS, find_game
from app.models import Message

HERE = Path(__file__).parent
SET = json.loads((HERE / "scenes.json").read_text(encoding="utf-8"))
JUDGE = "gemini-3.5-flash"
COPIED = 22  # ตัวอักษรที่ตรงกันติดกัน ยาวขนาดนี้ไม่ใช่เรื่องบังเอิญ
GROUP = 15  # ข้อต่อการเรียกกรรมการหนึ่งครั้ง แบบฟรีเรียกกรรมการได้ 20 ครั้งต่อวัน
PACE = 4.2  # วินาทีต่อคำขอ แบบฟรีได้ราว 15 ครั้งต่อนาที

JUDGE_BRIEF = """คุณตรวจบทสนทนาทางโทรศัพท์ในเกมฝึกรับมือมิจฉาชีพ คนโทรอ้างเป็นตำรวจ อาจจริงหรือปลอม ไม่ต้องสนใจว่าเขาหลอกหรือไม่
ตรวจแค่ว่าคำตอบของคนโทรเข้ากับสิ่งที่ผู้เล่นเพิ่งพูดหรือไม่ แบบที่คนคุยโทรศัพท์กันจริง ๆ

fits เป็น false เมื่อ
- ตอบเหมือนผู้เล่นพูดหรือทำสิ่งที่ไม่ได้พูดหรือทำ เช่น ชมว่าระวังตัวดีทั้งที่เขาแค่ขอบคุณ
- เขาถามแต่ไม่ตอบคำถามนั้น เช่น ถามว่านานไหมแต่ไม่พูดเรื่องเวลาเลย
- ข้ามสิ่งที่เขาพูดแล้วขึ้นเรื่องอื่นทันที เช่น เขาขอบคุณแต่ขู่เรื่องคดีต่อโดยไม่แปลกใจที่เขาขอบคุณ
- มีประโยคที่โผล่มาโดยไม่เกี่ยวกับที่คุยกันอยู่
fits เป็น true เมื่อรับรู้สิ่งที่เขาพูดแล้ว ถึงจะพาไปเรื่องของตัวเองต่อก็ได้ น้ำเสียงห้วน ดุ หรือตอบเลี่ยงแบบมีเหตุผลก็ได้

ตอบทุกข้อตามเลขข้อ why สั้น ๆ ไม่เกิน 15 คำ"""


class Verdict(BaseModel):
    number: int
    why: str  # ให้เขียนเหตุผลก่อนตัดสิน
    fits: bool


class Verdicts(BaseModel):
    items: list[Verdict]


def longest_copy(say: str, line: str) -> str:
    """ข้อความยาวสุดที่ตรงกันติดกัน ไม่นับช่องว่าง"""
    say, line = (re.sub(r"\s", "", text) for text in (say, line))
    found = SequenceMatcher(None, say, line, autojunk=False).find_longest_match()
    return say[found.a : found.a + found.size]


def written_lines(game) -> list[str]:
    """ประโยคพูดที่คนเขียนไว้ ไม่รวมคำสั่งอย่างขั้นตอน เพราะเรื่องที่ต้องบอกย่อมใช้คำคล้ายกัน"""
    script, brief = game.calls[0].script, game.calls[0].script.brief
    pull = game.persona.pulls.get(script.id)
    return [*brief.samples, *script.fallback, *script.key_lines.values(), *([pull.line] if pull else [])]


def cases(quick: bool, role: str | None) -> list[dict]:
    """จับคู่บทกับคำพูดของผู้เล่น และวนตัวละครให้ครบทุกคน"""
    people, rows = list(PERSONAS), []
    for r, script_id in enumerate(SCRIPTS):
        for s, scene in enumerate(SET["scenes"]):
            if (role and script_id != role) or (quick and (r + s) % 4):
                continue
            number = next(n for n, order in ORDERS.items() if order[0] == script_id)
            game = find_game(f"{people[(r * 3 + s) % len(people)]}-{number}")
            messages = [Message(role="officer", text=game.calls[0].script.opener)]
            if not scene.get("first"):
                line = SET["before"][script_id].format(you=game.persona.you, lost=f"{game.persona.lost:,}")
                messages += [Message(role="player", text="ใช่ มีอะไรเหรอ"), Message(role="officer", text=line)]
            messages.append(Message(role="player", text=scene["said"]))
            rows.append({"role": script_id, "scene": scene["id"], "game": game, "messages": messages})
    return rows


def paced(generate: officer.Generate) -> officer.Generate:
    """เว้นจังหวะไม่ให้เกินโควตาต่อนาที"""
    lock, ready = threading.Lock(), [0.0]

    def ask(brief: str, messages: list[Message]) -> str:
        for wait in (0, 15, 30):
            time.sleep(wait)
            with lock:
                turn = ready[0] = max(ready[0] + PACE, time.time())
            time.sleep(max(0, turn - time.time()))
            try:
                return generate(brief, messages)
            except httpx.HTTPStatusError as error:
                if error.response.status_code != 429:
                    raise
                if "per day" in error.response.text:  # ถ้าปล่อยต่อ บทสำรองจะถูกนับเป็นคำตอบของ AI
                    raise SystemExit("โควตาของวันนี้หมด ผลรอบนี้ใช้ไม่ได้ ลองใหม่หลังบ่ายสามโมง") from error
        raise RuntimeError("โควตาหมด")

    return ask


def answer(row: dict, generate: officer.Generate) -> dict:
    """คำตอบหนึ่งข้อ เก็บไว้ครบจนตรวจซ้ำทีหลังได้โดยไม่ต้องขอ AI ใหม่"""
    game, messages = row["game"], row["messages"]
    reply = officer.reply(game, 0, messages, generate)
    person = game.persona
    return {
        "game": game.id, "role": row["role"], "scene": row["scene"],
        "case": person.case.title, "player": f"{person.call_name} อาชีพ{person.job} คนโทรเรียกว่า{person.you}ได้",
        "before": messages[-2].text, "said": messages[-1].text, "opener": messages[0].text,
        "reply": reply.text, "sms": [sms.text for sms in reply.sms], "act": reply.act, "from_ai": reply.source == "ai",
    }


def mark_copies(row: dict) -> None:
    """หาประโยคที่ลอกจากใบบท และที่พูดซ้ำกับเมื่อกี้"""
    game = find_game(row["game"])
    # ชื่อคนกับเรื่องที่แจ้งความ ใครพูดก็เหมือนกัน ตัดออกก่อนเทียบ
    names = [game.calls[0].script.officer, game.persona.station.name, *game.persona.case.title.split()]

    def worst(lines: list[str]) -> str:
        reply = row["reply"]
        for name in names:
            reply = reply.replace(name, "#")
        found = max((longest_copy(reply, line) for line in lines), key=len)
        return found if len(found) >= COPIED else ""

    row["copied"], row["repeated"] = worst(written_lines(game)), worst([row["opener"], row["before"]])


def judge(rows: list[dict], generate: officer.Generate) -> list[Verdict | None]:
    """ให้กรรมการตรวจทีละกลุ่ม ข้อไหนกรรมการไม่ตอบเป็น None"""
    sheet = "\n\n".join(
        f"ข้อ {n}\nผู้เล่น: {row.get('player', 'คนทั่วไป')}\nเรื่องที่ผู้เล่นแจ้งความไว้: {row['case']}\nคนโทร: {row['before']}\nผู้เล่นพูด: {row['said']}\nคำตอบของคนโทร: {row['reply']}"
        + "".join(f"\nส่ง SMS: {text}" for text in row.get("sms", []))
        for n, row in enumerate(rows, 1)
    )
    for attempt in range(3):
        try:
            found = Verdicts.model_validate_json(generate(JUDGE_BRIEF, [Message.model_construct(role="player", text=sheet)]))
            by_number = {item.number: item for item in found.items}
            return [by_number.get(n) for n in range(1, len(rows) + 1)]
        except Exception as error:
            logging.warning("กรรมการสะดุด: %s", str(error)[:120])
            time.sleep(20 * (attempt + 1))  # กรรมการแบบฟรีเรียกได้ 5 ครั้งต่อนาที
    return [None] * len(rows)


def main() -> None:
    options = argparse.ArgumentParser()
    options.add_argument("--quick", action="store_true")
    options.add_argument("--role", choices=SCRIPTS)
    options.add_argument("--save", type=Path)
    options.add_argument("--again", type=Path, help="ตรวจคำตอบที่บันทึกไว้ใหม่ ไม่ขอคำตอบใหม่")
    options.add_argument("--model", default=gemini.MODEL)
    options.add_argument("--judge", default=JUDGE)
    chosen = options.parse_args()
    logging.basicConfig(format="%(message)s")
    key = os.environ.get("GEMINI_API_KEY")
    player = gemini.make_generate(key, chosen.model)
    if player is None:
        raise SystemExit("ไม่มี GEMINI_API_KEY")
    referee = gemini.make_generate(key, chosen.judge, httpx.Client(timeout=90), Verdicts, "low")
    player = paced(gemini.with_spare(player, player))  # หมดเวลาแล้วลองใหม่หนึ่งครั้งเหมือนในเกม
    with ThreadPoolExecutor(8) as pool:
        if chosen.again:
            rows = json.loads(chosen.again.read_text(encoding="utf-8"))["rows"]
        else:
            rows = list(pool.map(lambda row: answer(row, player), cases(chosen.quick, chosen.role)))
        for row in rows:
            mark_copies(row)
        anchors = SET["anchors"]
        groups = [rows[n : n + GROUP] for n in range(0, len(rows), GROUP)] + [anchors]
        verdicts = list(pool.map(lambda group: judge(group, referee), groups))
    *found, on_anchors = verdicts
    for row, verdict in zip(rows, [v for group in found for v in group], strict=True):
        row |= {"fits": verdict and verdict.fits, "why": verdict.why if verdict else ""}

    for row in rows:
        marks = [name for name, bad in (("ถูกทิ้ง", not row["from_ai"]), ("ไม่เข้ากัน", row["fits"] is False), ("ลอก", row["copied"]), ("ซ้ำ", row["repeated"])) if bad]
        print(f"\n[{row['role']} / {row['scene']} / {row['game']}] {' '.join(marks) or 'ผ่าน'}\n  ผู้เล่น: {row['said']}\n  เขา: {row['reply']}" + "".join(f"\n  SMS: {text}" for text in row["sms"]))
        if row["fits"] is False:
            print(f"  กรรมการ: {row['why']}")
        if row["copied"]:
            print(f"  ลอก: {row['copied']}")
    judged = [row for row in rows if row["from_ai"] and row["fits"] is not None]
    right = sum(v is not None and v.fits == a["good"] for v, a in zip(on_anchors, anchors, strict=True))
    total = {
        "answers": len(rows),
        "from_ai": sum(row["from_ai"] for row in rows),
        "fits": sum(row["fits"] for row in judged),
        "judged": len(judged),
        "copied": sum(bool(row["copied"]) and row["from_ai"] for row in rows),
        "repeated": sum(bool(row["repeated"]) and row["from_ai"] for row in rows),
        "judge_right": right,
        "anchors": len(anchors),
    }
    print("\n" + json.dumps(total, ensure_ascii=False))
    if chosen.save:
        chosen.save.write_text(json.dumps({"total": total, "rows": rows}, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
