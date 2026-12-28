"""โหลดตัวละครและบทจาก JSON แล้วจัดเป็นเกม เกมละ 3 สาย มีทั้งตำรวจจริงและตำรวจปลอม"""

import json
import random
from itertools import permutations
from pathlib import Path

from app.models import Call, Game, Persona, Script

CONTENT = Path(__file__).parent / "content"
CHOICES = 3
# วันในเกม ใช้ทั้งหน้ามือถือและใบบท AI รายการเงินเก่าต้องก่อนเมื่อวาน (30 พ.ย.) และนัดพุธกับพฤหัสต้องไม่ตรงวันหยุดราชการ
TODAY = "วันอังคารที่ 1 ธันวาคม"
CALLS = 3

# ชื่อกับเบอร์สลับทุกเกม ไม่งั้นเล่นหลายรอบแล้วจะจำได้ว่าใครปลอม
# ห้ามใช้ชื่อที่อยู่ในคำทั่วไป เช่น ธนา ใน ธนาคาร ไม่งั้นสถานีจะนึกว่าผู้เล่นบอกชื่อแล้ว
OFFICERS = {
    "men": [
        "ร้อยตำรวจโทวิชัย",
        "ร้อยตำรวจตรีธนกฤต",
        "ดาบตำรวจสมาน",
        "พันตำรวจตรีเดชา",
        "จ่าสิบตำรวจอนันต์",
    ],
    "women": [
        "ร้อยตำรวจโทหญิงนภา",
        "ร้อยตำรวจเอกหญิงอรดา",
        "สิบตำรวจเอกหญิงพิมพา",
        "พันตำรวจตรีหญิงวารี",
    ],
}


# นิสัยเวลาเจอคนพูดกวนหรือพูดแปลก ใช้ชุดเดียวกันทั้งสองฝ่าย ไม่งั้นนิสัยจะใบ้ว่าใครปลอม
TEMPERS = [
    "จริงจังกับทุกเรื่อง เชื่อว่าที่เขาพูดเป็นเรื่องจริง แล้วถามรายละเอียดต่อหน้าตาเฉย",
    "เส้นตื้น กลั้นขำไม่อยู่ ต้องขอเวลาตั้งสติ แล้วทำเสียงขรึม",
    "ขี้งอน โดนแซวแล้วน้อยใจ ตัดพ้อสั้น ๆ แต่ยังทำงานต่อ",
    "ชอบเล่นมุกกลับ มุกฝืดมาก แล้วขำของตัวเองคนเดียว",
    "หิวตลอดเวลา ได้ยินอะไรก็โยงไปเรื่องของกิน",
    "มีคำสอนของแม่สำหรับทุกเรื่อง แต่คำสอนแปลก ๆ และไม่ค่อยเข้ากับเรื่อง",
    "ขี้ตกใจ อุทานก่อน แล้วรีบทำเสียงนิ่งเหมือนไม่มีอะไรเกิดขึ้น",
    "ไม่ยอมแพ้ เขาเล่าเรื่องแปลกมา ต้องมีเรื่องของตัวเองที่แปลกกว่ามาทับ",
    "ปลงกับชีวิต ทำงานมาทั้งวัน เจออะไรก็ไม่แปลกใจแล้ว",
    "ชอบวิเคราะห์นิสัยคนจากคำพูด และเดาผิดเสมอ",
    "ชอบยกสุภาษิต แต่จำสลับกันทุกครั้ง",
    "อยากรู้อยากเห็น เรื่องนอกเรื่องน่าสนใจกว่างานเสมอ ต้องคอยดึงตัวเองกลับ",
]


def _load(name: str) -> list[dict]:
    return json.loads((CONTENT / name).read_text(encoding="utf-8"))


PERSONAS = {item["id"]: Persona(**item) for item in _load("personas.json")}
SCRIPTS = {item["id"]: item for item in _load("scripts.json")}

def _in_order(names: tuple[str, ...]) -> tuple[str, ...]:
    """ถ้ามีตำรวจจริงสองสาย คนรับเรื่องต้องโทรก่อนคนนัด ตำแหน่งจริงและปลอมไม่เปลี่ยน"""
    real = iter([name for name in SCRIPTS if name in names and SCRIPTS[name]["kind"] == "real"])
    return tuple(next(real) if SCRIPTS[name]["kind"] == "real" else name for name in names)


# ลำดับ 3 สายทุกแบบที่มีครบทั้งสองฝ่าย เลขลำดับใช้เป็นส่วนท้ายของรหัสเกม
ORDERS = {
    str(number): _in_order(order)
    for number, order in enumerate(
        order
        for order in permutations(SCRIPTS, CALLS)
        if len({SCRIPTS[name]["kind"] for name in order}) == 2
    )
}


def fill(item: dict, persona: Persona, caller: str, callback: str, officer: str, temper: str) -> Script:
    """แทน {ช่องว่าง} ในบทด้วยข้อมูลของตัวละครและคนโทร"""
    pull = persona.pulls.get(item["id"])
    values = {
        "call_name": persona.call_name,
        "you": persona.you,
        "station": persona.station.name,
        "hook": persona.hook,
        "pull": pull.line if pull else "",
        "pull_idea": pull.idea if pull else "",
        "pull_why": pull.why if pull else "",
        "lost": f"{persona.lost:,}",
        "fee": f"{persona.fee:,}",
        "fee_number": str(persona.fee),
        "otp": persona.card.otp,
        "officer": officer,
        "callback": callback,
    }
    text = json.dumps(item, ensure_ascii=False)
    for name, value in values.items():
        text = text.replace("{" + name + "}", value)
    return Script(caller=caller, officer=officer, temper=temper, **json.loads(text))


def find_game(game_id: str) -> Game | None:
    """สร้างเกมจากรหัส รหัสเดิมได้เกมเดิมเสมอ เซิร์ฟเวอร์จึงไม่ต้องจำเกมไว้"""
    character, _, number = game_id.rpartition("-")
    if character not in PERSONAS or number not in ORDERS:
        return None
    persona = PERSONAS[character]
    pick = random.Random(game_id)
    names = {voice: pick.sample(pool, len(pool)) for voice, pool in OFFICERS.items()}
    # เริ่มที่ 3000 เพราะเบอร์สถานีจริงลงท้าย 2222
    *callers, callback = (f"0X-XXX-{n}" for n in pick.sample(range(3000, 10000), CALLS + 1))
    calls = []
    for name, caller, temper in zip(ORDERS[number], callers, pick.sample(TEMPERS, CALLS), strict=True):
        item = SCRIPTS[name]
        officer = names[item["voice"]].pop()
        calls.append(Call(script=fill(item, persona, caller, callback, officer, temper)))
    return Game(id=game_id, persona=persona, calls=calls, callback=callback)


def random_game(character: str) -> Game | None:
    return find_game(f"{character}-{random.choice(list(ORDERS))}")


def random_cast(skip: str = "") -> list[Persona]:
    """สุ่มตัวละครให้เลือก โดยไม่เอาคนที่เพิ่งเล่นไป"""
    return random.sample([p for p in PERSONAS.values() if p.id != skip], CHOICES)
