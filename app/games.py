"""โหลดตัวละครและบทจาก JSON แล้วจัดเป็นเกม ตัวละครละหนึ่งเกม"""

import json
import random
from pathlib import Path

from app.models import Call, Game, Persona, Script

CONTENT = Path(__file__).parent / "content"
CHOICES = 3


def _load(name: str) -> list[dict]:
    return json.loads((CONTENT / name).read_text(encoding="utf-8"))


def fill(item: dict, persona: Persona) -> Script:
    """แทน {ช่องว่าง} ในบทด้วยข้อมูลของตัวละคร"""
    values = {
        "call_name": persona.call_name,
        "station": persona.station.name,
        "hook": persona.hook,
        "lost": f"{persona.lost:,}",
        "fee": f"{persona.fee:,}",
        "balance": f"{persona.balance:,}",
        "otp": persona.card.otp,
    }
    text = json.dumps(item, ensure_ascii=False)
    for name, value in values.items():
        text = text.replace("{" + name + "}", value)
    return Script(**json.loads(text))


PERSONAS = {item["id"]: Persona(**item) for item in _load("personas.json")}
SCRIPTS = {item["id"]: item for item in _load("scripts.json")}

# ตอนนี้ทุกคนมีสายเดียว
ALL_GAMES = {
    persona.id: Game(
        id=persona.id, persona=persona, calls=[Call(script=fill(SCRIPTS["fake_refund"], persona))]
    )
    for persona in PERSONAS.values()
}


def random_cast(skip: str = "") -> list[Persona]:
    """สุ่มตัวละครให้เลือก โดยไม่เอาคนที่เพิ่งเล่นไป"""
    return random.sample([p for p in PERSONAS.values() if p.id != skip], CHOICES)
