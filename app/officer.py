"""เลือกคำตอบของคนที่โทรมา จาก AI หรือจากบทที่เขียนไว้ และคนที่รับสายตอนผู้เล่นโทรเช็ก"""

import logging
import re
from collections.abc import Callable
from difflib import SequenceMatcher

import httpx

from app import prompt
from app.leak_checker import normalize_digits
from app.models import Game, Message, Reply, Script

log = logging.getLogger(__name__)

# รับใบบทกับบทสนทนา คืนคำพูด เปลี่ยนเจ้าของ AI ได้โดยส่งฟังก์ชันอื่นมาแทน
Generate = Callable[[str, list[Message]], str]

MAX_PLAYER_MESSAGES = 6
MAX_MESSAGE_LENGTH = 300
MAX_AI_LENGTH = 300
MAX_REPEAT = 15  # ตัวอักษรที่ซ้ำกันติดต่อกันได้ ก่อนถือว่าพูดประโยคเดิม

# คำที่หลุดออกมาแล้วเกมเสีย ไม่ว่าฝ่ายไหนพูด
BROKEN = re.compile(
    r"https?:|www\.|\.(?:com|net|org|th)\b|0X-|[*#\[\]{}<>]|\bAI\b|เอไอ|ปัญญาประดิษฐ์|โมเดลภาษา|prompt"
    r"|ในเกม|เกมนี้|ใบบท|บทบาท|ตัวละคร|ผู้เล่น|เรื่องแต่ง|นักแสดง|ตัวปลอม|ตำรวจปลอม"
    r"|(?:ผม|ดิฉัน|ฉัน|เรา)\s*(?:คือ|เป็น)\s*(?:มิจฉาชีพ|โจร|คนร้าย|สแกมเมอร์)|แอดไลน์|ติดตั้งแอป",
    re.IGNORECASE,
)
# ตัวจริงห้ามพูดถึงเรื่องพวกนี้เลย ไม่งั้นเฉลยจะผิด
SENSITIVE = re.compile(r"OTP|รหัส|เลขบัตร|เลขบัญชี|เลขประจำตัว|โอน", re.IGNORECASE)


def is_allowed(text: str, game: Game, script: Script) -> bool:
    """คำตอบของ AI ใช้ได้ไหม ถ้าไม่ได้จะทิ้งแล้วใช้บทสำรอง"""
    if not text or len(text) > MAX_AI_LENGTH or BROKEN.search(text):
        return False
    if script.kind == "real" and SENSITIVE.search(text):
        return False
    known = {str(game.persona.lost), str(game.persona.fee)}
    numbers = re.findall(r"\d[\d,]*\d", normalize_digits(text))
    return all(len(n) < 3 or n in known for n in (found.replace(",", "") for found in numbers))


def repeats(text: str, line: str) -> bool:
    """AI พูดประโยคที่โค้ดกำลังจะต่อท้ายไปแล้วหรือเปล่า"""
    match = SequenceMatcher(None, text, line, autojunk=False).find_longest_match()
    return match.size > MAX_REPEAT


def improvise(
    game: Game, script: Script, messages: list[Message], turn: int, generate: Generate
) -> str | None:
    """คำตอบจาก AI หรือ None ถ้า AI ล่มหรือตอบแบบที่ใช้ไม่ได้"""
    brief = prompt.build(game, script, messages, turn, MAX_PLAYER_MESSAGES)
    hidden = [message.model_copy(update={"text": prompt.hide_numbers(message.text)}) for message in messages]
    try:
        text = " ".join(generate(brief, hidden).split()).strip("\"“” ")
    except Exception as error:  # AI พังแบบไหน เกมก็ต้องเล่นต่อได้
        status = error.response.status_code if isinstance(error, httpx.HTTPStatusError) else ""
        log.warning("AI ใช้ไม่ได้: %s %s", type(error).__name__, status)
        return None
    line = prompt.scripted(script, turn)
    if not is_allowed(text, game, script) or repeats(text, line):
        log.warning("ทิ้งคำตอบของ AI ในบท %s ครั้งที่ %d", script.id, turn)
        return None
    return " ".join(filter(None, [text, line]))


def reply(
    game: Game, call_index: int, messages: list[Message], generate: Generate | None = None
) -> Reply:
    script = game.calls[call_index].script
    turn = sum(message.role == "player" for message in messages)

    text = improvise(game, script, messages, turn, generate) if generate else None
    source = "ai" if text else "script"
    if text is None:
        text = " ".join(filter(None, [script.fallback[turn - 1], script.key_lines.get(turn)]))

    ended = turn == MAX_PLAYER_MESSAGES
    asks = script.transfer and turn == script.transfer.after
    return Reply(
        text=text,
        source=source,
        sms=script.sms.get(turn, []),
        transfer=script.transfer if asks else None,
        ended=ended,
    )


def dial(game: Game, call_index: int, number: str) -> str | None:
    """คำตอบจากเบอร์ที่ผู้เล่นโทรไปเช็ก คืน None ถ้าไม่มีเบอร์นี้ในเกม"""
    if number == game.persona.station.phone:
        return game.calls[call_index].script.dial["official"]
    if number == game.callback:  # เบอร์นี้เป็นของโจรคนเดิม แม้จะโทรตอนสายอื่น
        for call in game.calls:
            if "callback" in call.script.dial:
                return call.script.dial["callback"]
    return None
