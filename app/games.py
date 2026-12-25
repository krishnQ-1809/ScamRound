"""โหลดตัวละครและบทจาก JSON แล้วจัดเป็นเกม"""

import json
import random
from pathlib import Path

from app.models import Call, Game, Persona, Script

CONTENT = Path(__file__).parent / "content"


def _load(name: str) -> list[dict]:
    return json.loads((CONTENT / name).read_text(encoding="utf-8"))


PERSONAS = [Persona(**item) for item in _load("personas.json")]
SCRIPTS = {item["id"]: Script(**item) for item in _load("scripts.json")}

# โครงแรกมีเกมเดียว สายเดียว
ALL_GAMES = {
    "g01": Game(id="g01", persona=PERSONAS[0], calls=[Call(script=SCRIPTS["fake_refund"])]),
}


def random_game() -> Game:
    return random.choice(list(ALL_GAMES.values()))
