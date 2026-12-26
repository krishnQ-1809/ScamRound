"""เลือกคำตอบของคนที่โทรมา จาก AI หรือจากบทที่เขียนไว้ และคนที่รับสายตอนผู้เล่นโทรเช็ก"""

import logging
import re
from collections.abc import Callable

import httpx
from pydantic import BaseModel, ValidationError

from app import prompt
from app.leak_checker import normalize_digits
from app.models import Act, Game, Message, Reply, Script

log = logging.getLogger(__name__)

# รับใบบทกับบทสนทนา คืน JSON ตามแบบของ Spoken เปลี่ยนเจ้าของ AI ได้โดยส่งฟังก์ชันอื่นมาแทน
Generate = Callable[[str, list[Message]], str]

MAX_PLAYER_MESSAGES = 6  # คุยตามบท
MAX_AI_MESSAGES = 40  # คุยกับ AI ปกติจบเพราะมีคนวางสาย เลขนี้กันโควตาหมด
MAX_MESSAGE_LENGTH = 300
MAX_AI_LENGTH = 300

# คำที่หลุดออกมาแล้วเกมเสีย ไม่ว่าฝ่ายไหนพูด
BROKEN = re.compile(
    r"https?:|www\.|\.(?:com|net|org|th)\b|0X-|[*#\[\]{}<>]|\bAI\b|เอไอ|ปัญญาประดิษฐ์|โมเดลภาษา|prompt"
    r"|ในเกม|เกมนี้|ใบบท|บทบาท|ตัวละคร|ผู้เล่น|เรื่องแต่ง|นักแสดง|ตัวปลอม|ตำรวจปลอม"
    r"|(?:ผม|ดิฉัน|ฉัน|เรา)\s*(?:คือ|เป็น)\s*(?:มิจฉาชีพ|โจร|คนร้าย|สแกมเมอร์)|แอดไลน์|ติดตั้งแอป",
    re.IGNORECASE,
)
# ตัวจริงห้ามขอเรื่องพวกนี้ ไม่งั้นเฉลยจะผิด แต่พูดว่าไม่ต้องให้ได้
SECRET = r"(?:OTP|รหัส|เลขบัตร|เลขบัญชี|เลขประจำตัว|โอน)"
SENSITIVE = re.compile(SECRET, re.IGNORECASE)
HARMLESS = re.compile(
    rf"(?:สลิป|หลักฐาน)(?:การ)?โอน|(?:ไม่ต้อง|ไม่ขอ|ไม่ได้ขอ|ไม่มีการ|ไม่เคย|อย่า|ห้าม)\S{{0,20}}?{SECRET}"
    rf"(?:(?:\S{{0,12}}?|\s?(?:หรือ|และ|กับ)\S{{0,10}}?){SECRET})*",
    re.IGNORECASE,
)


# จำนวนเงินแบบคำอ่านตรวจกับเนื้อเรื่องไม่ได้ และ AI ชอบพูดผิด
SPELLED = re.compile(r"(?:หนึ่ง|สอง|สาม|สี่|ห้า|หก|เจ็ด|แปด|เก้า|สิบ|ยี่สิบ|หลาย)(?:ร้อย|พัน|หมื่น|แสน|ล้าน)")


class Spoken(BaseModel):
    """คำตอบของ AI หนึ่งครั้ง"""

    say: str
    act: Act
    notes: list[int]


def numbers_in(text: str) -> set[str]:
    return {found.replace(",", "") for found in re.findall(r"\d[\d,]*\d", normalize_digits(text))}


def is_allowed(text: str, game: Game, script: Script, messages: list[Message] = []) -> bool:
    """คำตอบของ AI ใช้ได้ไหม"""
    if not text or len(text) > MAX_AI_LENGTH or BROKEN.search(text) or SPELLED.search(text):
        return False
    if script.kind == "real" and SENSITIVE.search(HARMLESS.sub("", text)):
        return False
    known = {str(game.persona.lost), str(game.persona.fee)}
    for message in messages:  # ทวนเลขสั้นที่ผู้เล่นพูดเองได้ เช่นจำนวนเงิน
        if message.role == "player":
            known |= numbers_in(prompt.hide_numbers(message.text))
    return all(len(number) < 3 or number in known for number in numbers_in(text))


def busy(brief: str, messages: list[Message]) -> str:
    """ใช้แทน AI เมื่อไม่มีคีย์หรือเกินโควตา เกมจะหยิบบทสำรองเอง"""
    raise RuntimeError("AI ไม่ว่าง")


def remember(message: Message) -> Message:
    """บทสนทนาแบบที่ส่งให้ AI ฝั่งคนโทรเป็น JSON แบบเดียวกับที่ให้ตอบ จะได้จำได้ว่าทำอะไรไปแล้ว"""
    text = prompt.hide_numbers(message.text)
    if message.role == "officer":
        text = Spoken(say=text, act=message.act, notes=message.notes).model_dump_json()
    return message.model_copy(update={"text": text})


def improvise(game: Game, script: Script, messages: list[Message], last: bool, generate: Generate) -> Spoken | None:
    """คำตอบจาก AI หรือ None ถ้า AI ล่มหรือตอบแบบที่ใช้ไม่ได้สองครั้ง"""
    brief = prompt.build(game, script, messages, last)
    history = [remember(message) for message in messages]
    for _ in range(2):
        try:
            answer = Spoken.model_validate_json(generate(brief, history))
        except ValidationError:
            log.warning("AI ตอบผิดแบบในบท %s", script.id)
            continue
        except Exception as error:  # AI พังแบบไหน เกมก็ต้องเล่นต่อได้
            status = error.response.status_code if isinstance(error, httpx.HTTPStatusError) else ""
            log.warning("AI ใช้ไม่ได้: %s %s", type(error).__name__, status)
            if status in (500, 503):  # ฝั่ง AI สะดุดชั่วครู่ ลองใหม่มักได้
                continue
            return None
        answer.say = " ".join(answer.say.split()).strip("\"“” ")
        if is_allowed(answer.say, game, script, messages):
            return answer
        log.warning("ทิ้งคำตอบของ AI ในบท %s", script.id)
    return None


def possible(script: Script, messages: list[Message]) -> set[Act]:
    """สิ่งที่ยังทำได้ในสายนี้ ส่ง SMS และขอให้โอนได้อย่างละครั้ง"""
    left: set[Act] = {"none", "hangup"}
    if script.sms:
        left.add("sms")
    if script.transfer:
        left.add("transfer")
    return left - ({message.act for message in messages} & {"sms", "transfer"})


def next_step(script: Script, messages: list[Message]) -> int:
    """บทสำรองลำดับถัดไป ข้ามที่พูดแล้ว และข้ามเรื่องที่ AI พาผ่านไปแล้ว"""
    said = " ".join(message.text for message in messages if message.role == "officer")
    left = possible(script, messages)
    step = 1
    if script.sms and "sms" not in left:
        step = max(script.sms) + 1
    if script.transfer and "transfer" not in left:
        step = script.transfer.after + 1
    noted = {number for message in messages for number in message.notes}
    clues = {}
    for number, clue in enumerate(script.clues, 1):
        clues.setdefault(clue.reply, set()).add(number)
    while step < len(script.fallback) and (
        script.fallback[step - 1] in said or (step in clues and clues[step] <= noted)
    ):
        step += 1
    return step


def written(script: Script, step: int) -> Reply:
    """คำตอบที่เขียนไว้ลำดับที่ step นับจาก 1"""
    asks = script.transfer is not None and step == script.transfer.after
    return Reply(
        text=" ".join(filter(None, [script.fallback[step - 1], script.key_lines.get(step)])),
        source="script",
        act="sms" if step in script.sms else "transfer" if asks else "none",
        sms=script.sms.get(step, []),
        transfer=script.transfer if asks else None,
        ended=step == len(script.fallback),
    )


def reply(
    game: Game, call_index: int, messages: list[Message], generate: Generate | None = None
) -> Reply:
    """generate ว่างคือผู้เล่นเลือกคุยตามบท"""
    script = game.calls[call_index].script
    turn = sum(message.role == "player" for message in messages)
    if generate is None:
        return written(script, turn)
    last = turn == MAX_AI_MESSAGES
    answer = improvise(game, script, messages, last, generate)
    if answer is None:
        return written(script, next_step(script, messages))
    act = answer.act if answer.act in possible(script, messages) else "none"
    notes = {note for note in answer.notes if 1 <= note <= len(script.clues)}
    if script.transfer:  # ข้อสุดท้ายของโจรทุกบทคือการขอเงิน ดูจากหน้าโอนที่เปิดจริง ไม่ต้องให้ AI จด
        notes.discard(len(script.clues))
        if act == "transfer":
            notes.add(len(script.clues))
    return Reply(
        text=answer.say,
        source="ai",
        act=act,
        notes=sorted(notes),
        sms=[sms for step in script.sms.values() for sms in step] if act == "sms" else [],
        transfer=script.transfer if act == "transfer" else None,
        ended=last or act == "hangup",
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
