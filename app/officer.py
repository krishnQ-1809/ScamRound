"""คำตอบของคนที่โทรมา จาก AI หรือจากบทสำรองตอน AI ใช้ไม่ได้ และคนที่รับสายตอนผู้เล่นโทรเช็ก"""

import logging
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from difflib import SequenceMatcher

import httpx
from pydantic import BaseModel, ValidationError

from app import notebook, prompt
from app.leak_checker import normalize_digits
from app.models import Act, Game, Idea, Kind, Message, Reply, Script, Sms

log = logging.getLogger(__name__)

# รับใบบทกับบทสนทนา คืน JSON ตามแบบของ Spoken เปลี่ยนเจ้าของ AI ได้โดยส่งฟังก์ชันอื่นมาแทน
Generate = Callable[[str, list[Message]], str]

MAX_PLAYER_MESSAGES = 40  # ปกติจบเพราะมีคนวางสาย เลขนี้กันโควตาหมด
MAX_DIAL_MESSAGES = 10  # คุยกับคนรับสายตอนโทรไปเช็ก
REMEMBERED = 20  # คนรับสายจำข้อความจากสายก่อน ๆ ได้เท่านี้
MAX_MESSAGE_LENGTH = 300
MAX_SMS_LENGTH = 200
MAX_AI_LENGTH = 300

# คำที่หลุดออกมาแล้วเกมเสีย ไม่ว่าฝ่ายไหนพูด
BROKEN = re.compile(
    r"https?:|www\.|\.(?:com|net|org|th)\b|0X-|[*#\[\]{}<>]|\bAI\b|เอไอ|ปัญญาประดิษฐ์|โมเดลภาษา|prompt"
    r"|ในเกม|เกมนี้|ใบบท|บทบาท|ตัวละคร|ผู้เล่น|เรื่องแต่ง|นักแสดง"
    r"|(?:ผม|ดิฉัน|ฉัน|เรา)\s*(?:คือ|เป็น)\s*(?:มิจฉาชีพ|โจร|คนร้าย|สแกมเมอร์|ตัวปลอม|ตำรวจปลอม)|แอดไลน์|ติดตั้งแอป",
    re.IGNORECASE,
)
# ตัวจริงห้ามขอเรื่องพวกนี้ ไม่งั้นเฉลยจะผิด แต่พูดว่าไม่ต้องให้ได้
SECRET = r"(?:OTP|รหัส|เลขบัตร|เลขบัญชี|เลขประจำตัว|โอน)"
SENSITIVE = re.compile(SECRET, re.IGNORECASE)
HARMLESS = re.compile(
    # ถามถึงการโอนที่เกิดไปแล้ว เช่น โอนไปตอนกี่โมง หลังโอนแล้วเขาพูดอะไร
    r"(?:ตอน|เวลา|หลัง(?:จาก)?)(?:ที่)?(?:คุณ|ลุง|ยาย|ครู)?โอน(?:เงิน)?(?!\S{0,8}(?:มา|ให้ผม|ให้ดิฉัน|ให้เรา|บัญชี))"
    r"|(?<!ช่วย)(?<!ให้)โอน(?:(?!มา|ให้ผม|ให้ดิฉัน|ให้เรา|บัญชี)\S){0,30}?\s?(?:ตอน(?!นี้)|กี่โมง|เมื่อ(?:ไหร่|ไร|วาน)|ช่วงไหน|เวลา(?:ไหน|กี่|เท่า|ประมาณ))|"
    rf"(?:สลิป|หลักฐาน)(?:การ)?โอน|(?:ไม่ต้อง|ไม่ขอ|ไม่ได้ขอ|ไม่มี|ไม่เคย|อย่า|ห้าม)\S{{0,20}}?(?:ข้อมูล\S{{0,12}}?\s?(?:หรือ|และ)\S{{0,6}}?)?{SECRET}"
    rf"(?:(?:\S{{0,12}}?|\s?(?:หรือ|และ|กับ)\S{{0,10}}?){SECRET})*",
    re.IGNORECASE,
)


# จำนวนเงินแบบคำอ่านตรวจกับเนื้อเรื่องไม่ได้ และ AI ชอบพูดผิด
SPELLED = re.compile(r"(?:หนึ่ง|สอง|สาม|สี่|ห้า|หก|เจ็ด|แปด|เก้า|สิบ|ยี่สิบ|หลาย)(?:ร้อย|พัน|หมื่น|แสน|ล้าน)")


# พูดว่าส่งข้อความให้ แต่อาจลืมเขียนข้อความ
RANK = re.compile(r"^(?:ร้อย|พัน|สิบ|จ่าสิบ|ดาบ)ตำรวจ(?:ตรี|โท|เอก)?(?:หญิง)?")  # ผู้เล่นมักบอกแค่ชื่อ
# คนรับสายพูดเหมือนเป็นคนที่โทรหาผู้เล่นเอง
AS_CALLER = re.compile(r"ฉัน(?:เอง|คือคน|เป็นคน|เป็นผู้)?\s*(?:กำลัง|ได้|จะ|เพิ่ง|ก็)*\s*(?:ดูแล|รับผิดชอบ|โทรหา|โทรไปหา|ทำคดี)")
CLAIMS_SMS = re.compile(r"(?<!ต้อง)(?<!อย่า)(?<!ไม่ได้)ส่ง\S{0,20}(?:SMS|เอสเอ็มเอส|ข้อความ|รหัส|รายละเอียด)|(?:SMS|เอสเอ็มเอส|ข้อความ|รหัส)\S{0,15}ส่งไป", re.IGNORECASE)
# ผู้เล่นบอกว่ามีคนโทรมาก่อนแล้ว
CALLED_BEFORE = re.compile(
    r"มีคนโทร|(?:ตำรวจ|เจ้าหน้าที่|สถานี|อีกคน|คนก่อน|เมื่อกี้|ก่อนหน้า|สายก่อน|สายแรก)\S*\s?\S*(?<!ไม่)โทร\S*(?:มา|หา)"
    r"|โทรมา\S{0,8}(?:แล้ว|ก่อนหน้า|อีก|รอบ)"
)
# ตัวจริงไม่รู้ว่าสายก่อนเป็นใคร เดาผิดแล้วผู้เล่นจะตัดสินผิดตาม
GUESS = re.compile(r"(?:สาย|คน)(?:นั้น|ก่อน|แรก|เมื่อกี้|ที่แล้ว)\S{0,20}?(?:ปลอม|มิจฉาชีพ|แอบอ้าง|โจร|ตัวจริง|ของจริง)(?!\S{0,6}(?:หรือ|ไหม|มั้ย))")
PHONE = re.compile(r"0[\dxX](?:[- ]?[\dxX]){6,8}(?![\dxX])")  # เบอร์ที่ AI แต่งเอง เช่น 02-xxx-xxxx
ALIKE = 0.85  # เหมือนกันเกินนี้ถือว่าพูดซ้ำ
REPEATED = "ซ้ำกับที่พูดไปแล้ว ให้พูดเรื่องใหม่หรือพูดด้วยคำอื่น"
NOT_ASKED = "ยังไม่ได้ถามว่าตำรวจที่โทรหาเขาชื่ออะไร"
IGNORED = "เลขที่เขาเพิ่งบอกใช้ไม่ได้ แต่คุณพูดเหมือนใช้ได้ ต้องบอกเขาว่าเลขใช้ไม่ได้ แล้วขอใหม่"
NOTICED = re.compile(r"ไม่ได้|ไม่ถูก|ไม่ตรง|ไม่ครบ|ไม่พบ|ไม่เจอ|ไม่ผ่าน|ไม่ขึ้น|ผิด|อีกครั้ง|อีกที|อีกรอบ|ใหม่|ทวน")
NAGGING = "เพิ่งถามหรือขอเรื่องนี้ไปในคำตอบที่แล้ว ให้ตอบเฉพาะสิ่งที่เขาเพิ่งพูดแล้วหยุดแค่นั้น ไม่ต้องถามหรือขออะไร"
MINOR = (REPEATED, NAGGING, NOT_ASKED, IGNORED)  # แก้ไม่ได้ก็ยังดีกว่าไม่ได้คำตอบ
BYE = re.compile(r"ขอบคุณ|ขอบใจ|สวัสดี|แค่นี้|บาย")
ASKS_NAME = re.compile(r"ชื่อ|ท่านไหน|ท่านใด|คนไหน|ใคร")
FOREIGN = re.compile(r"[^\W\d_A-Za-zก-๛]|\ufffd|[ก-๛][a-z]|[a-z][ก-๛]|[0-9][ะ-\u0e3aๅ็-\u0e4e]|[เ-ไ][0-9]")  # AI หลุดอักษรอื่นหรือเลขปนมากลางคำไทย เช่น ปล2า
NOISE = {
    "women": ["ขอโทษนะคะ สัญญาณไม่ค่อยดี เมื่อกี้พูดว่าอะไรนะคะ", "ยังได้ยินไม่ชัดเลยค่ะ ขออีกทีได้ไหมคะ"],
    "men": ["เมื่อกี้สัญญาณไม่ค่อยดี พูดอีกทีได้ไหมครับ", "ยังได้ยินไม่ชัดเลยครับ ขออีกที"],
}
NOISES = {text for texts in NOISE.values() for text in texts}
CODE, NUMBER = "[รหัส]", "[เบอร์]"  # AI ไม่รู้เลขจริง จึงเขียนช่องว่างไว้ให้โค้ดเติม


class Spoken(BaseModel):
    """คำตอบของ AI หนึ่งครั้ง ลำดับช่องมีผล: ให้สรุปสิ่งที่ผู้เล่นเพิ่งพูดก่อนคิดคำตอบ"""

    heard: str
    got: list[Idea]
    say: str
    sms: str
    act: Act
    notes: list[int]


def numbers_in(text: str) -> set[str]:
    return {found.replace(",", "") for found in re.findall(r"\d[\d,]*\d", normalize_digits(text))}


def is_allowed(text: str, game: Game, kind: Kind, messages: list[Message] = []) -> bool:
    """คำตอบของ AI ใช้ได้ไหม"""
    if not text or len(text) > MAX_AI_LENGTH or BROKEN.search(text) or SPELLED.search(text) or FOREIGN.search(text):
        return False
    if kind == "real" and SENSITIVE.search(HARMLESS.sub("", text)):
        return False
    known = {str(game.persona.lost), str(game.persona.fee)}
    for message in messages:  # ทวนเลขสั้นที่ผู้เล่นพูดเองได้ เช่นจำนวนเงิน
        if message.role == "player":
            known |= numbers_in(prompt.hide_numbers(message.text))
    return all(len(number) < 3 or number in known for number in numbers_in(text))


def busy(brief: str, messages: list[Message]) -> str:
    """ใช้แทน AI เมื่อไม่มีคีย์หรือเกินโควตา เกมจะหยิบบทสำรองเอง"""
    raise RuntimeError("AI ไม่ว่าง")


def repeats(text: str, messages: list[Message]) -> bool:
    """พูดเกือบเหมือนที่พูดไปแล้ว คำสั้น ๆ อย่างครับหรือค่ะพูดซ้ำได้"""
    return len(text) > 12 and any(
        SequenceMatcher(None, text, message.text, autojunk=False).ratio() >= ALIKE
        for message in messages
        if message.role == "officer"
    )


def unclear(script_officer: str, messages: list[Message]) -> Reply | None:
    """AI สะดุด ให้คนในสายบอกว่าได้ยินไม่ชัด แล้วผู้เล่นส่งใหม่ ดีกว่าพูดบทที่ไม่เกี่ยวกับที่คุยกัน None คือสะดุดบ่อยเกินไปแล้ว"""
    times = sum(message.text in NOISES for message in messages)
    if times >= len(NOISE["men"]):
        return None
    return Reply(text=NOISE["women" if "หญิง" in script_officer else "men"][times], source="noise", ended=False)


def heard_only(messages: list[Message]) -> list[Message]:
    """ตัดช่วงที่ได้ยินไม่ชัดออก ทั้งคำพูดที่ไม่ได้ยินและคำขอให้พูดใหม่"""
    kept = []
    for message in messages:
        if message.role == "officer" and message.text in NOISES:
            if kept and kept[-1].role == "player":
                kept.pop()
        else:
            kept.append(message)
    return kept


def sms_from(text: str, game: Game, script: Script, messages: list[Message]) -> Sms | None:
    """SMS ที่จะเข้ามือถือจริงจากที่ AI เขียน หรือ None ถ้าส่งไม่ได้"""
    if "callback" in script.dial:  # เขียนเบอร์แทนช่องว่าง เจตนาคือเบอร์เดียวกัน ใส่เบอร์ในเกมให้ ผู้เล่นจะได้กดโทรได้
        text = PHONE.sub(NUMBER, text)
    has_code, has_number = CODE in text, NUMBER in text
    if has_code and not (script.kind == "fake" and "otp" in script.brief.wants):
        return None
    if has_number and "callback" not in script.dial:
        return None
    if has_code:  # รหัสมาจากธนาคาร โจรแต่งข้อความเองไม่ได้
        return next(sms for step in script.sms.values() for sms in step)
    if len(text) > MAX_SMS_LENGTH or not is_allowed(text.replace(NUMBER, "เบอร์"), game, script.kind, messages):
        return None
    return Sms(sender=game.persona.station.name, text=text.replace(NUMBER, game.callback))


def remember(message: Message) -> Message:
    """บทสนทนาแบบที่ส่งให้ AI ฝั่ง AI เป็น JSON จะได้จำได้ว่าทำอะไรไปแล้ว"""
    text = prompt.hide_numbers(message.text)
    if message.role == "officer":
        said = Spoken(heard="", got=message.got, say=text, sms=message.wrote, act=message.act, notes=message.notes)
        text = said.model_dump_json(exclude={"heard"})
    elif message.held:
        text = f"(พักสายคุณไปครู่หนึ่งแล้วกลับมา) {text}"
    return message.model_copy(update={"text": text})


def improvise(brief: str, messages: list[Message], generate: Generate, problem: Callable[[Spoken], str]) -> Spoken | None:
    """คำตอบจาก AI หรือ None ถ้า AI ล่มหรือตอบแบบที่ใช้ไม่ได้สองครั้ง problem บอกว่าคำตอบผิดตรงไหน ว่างคือใช้ได้"""
    history = [remember(message) for message in messages]
    advice, alike = "", None
    for _ in range(2):
        try:
            answer = Spoken.model_validate_json(generate(brief + advice, history))
        except ValidationError:
            log.warning("AI ตอบผิดแบบ")
            continue
        except Exception as error:  # AI พังแบบไหน เกมก็ต้องเล่นต่อได้
            status = error.response.status_code if isinstance(error, httpx.HTTPStatusError) else ""
            log.warning("AI ใช้ไม่ได้: %s %s", type(error).__name__, status)
            if status in (500, 503):  # ฝั่ง AI สะดุดชั่วครู่ ลองใหม่มักได้
                continue
            return alike
        answer.say, answer.sms = (" ".join(text.split()).strip("\"“” ").replace("หหลัก", "หกหลัก") for text in (answer.say, answer.sms))
        if not (found := problem(answer)):
            return answer
        log.warning("ทิ้งคำตอบของ AI: %s", found)
        if found in MINOR:
            alike = answer
        advice = f"\n\nคำตอบก่อนหน้านี้ใช้ไม่ได้เพราะ{found} ให้ตอบใหม่"
    return alike


def possible(script: Script, messages: list[Message]) -> set[Act]:
    """สิ่งที่ยังทำได้ในสายนี้ เปิดหน้าโอนได้ครั้งเดียว"""
    asked = any(message.act == "transfer" for message in messages)
    return {"none", "hangup", "transfer"} if script.transfer and not asked else {"none", "hangup"}


def next_step(script: Script, messages: list[Message]) -> int:
    """บทสำรองลำดับถัดไป ข้ามที่พูดแล้ว และข้ามเรื่องที่ AI พาผ่านไปแล้ว"""
    said = " ".join(message.text for message in messages if message.role == "officer")
    left = possible(script, messages)
    step = 1
    if script.sms and prompt.sent(messages):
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
        act="transfer" if asks else "none",
        wrote=" ".join(prompt.hide_numbers(sms.text) for sms in script.sms.get(step, [])),
        sms=script.sms.get(step, []),
        transfer=script.transfer if asks else None,
        ended=step == len(script.fallback),
    )


def reply(game: Game, call_index: int, messages: list[Message], generate: Generate = busy) -> Reply:
    script = game.calls[call_index].script

    def by_script() -> Reply:
        """ตอบตามบทสำรอง ถ้าเขาเพิ่งบอกว่ามีคนโทรมาแล้ว ให้ตอบเรื่องนั้นก่อน"""
        answer = written(script, next_step(script, messages))
        said = any(script.earlier in message.text for message in messages)
        if call_index and not said and CALLED_BEFORE.search(messages[-1].text):
            answer.text = f"{script.earlier} {answer.text}"
        return answer

    last = sum(message.role == "player" for message in messages) >= MAX_PLAYER_MESSAGES
    everything, messages = messages, heard_only(messages)
    can_send = len(prompt.sent(messages)) < prompt.MAX_SMS

    def problem(answer: Spoken) -> str:
        if not is_allowed(answer.say, game, script.kind, messages):
            return "มีคำหรือตัวเลขที่ห้ามใช้"
        if script.kind == "real" and GUESS.search(answer.say):
            return "เดาว่าสายก่อนจริงหรือปลอม คุณไม่รู้ ให้บอกว่ายืนยันแทนไม่ได้"
        if repeats(answer.say, messages):
            return REPEATED
        if prompt.nags(script, answer.say, messages):
            return NAGGING
        if prompt.just_wrong(game, script, messages) and not NOTICED.search(answer.say):
            return IGNORED
        if answer.sms and can_send and not sms_from(answer.sms, game, script, messages):
            return "SMS มีคำหรือตัวเลขที่ห้ามใช้ หรือยาวเกินไป"
        if not answer.sms and not prompt.sent(messages) and CLAIMS_SMS.search(answer.say):
            return "พูดว่าส่งข้อความให้ แต่ช่อง sms ว่าง"
        return ""

    answer = improvise(prompt.build(game, script, messages, last, earlier=call_index > 0), messages, generate, problem)
    if answer is None:
        if generate is not busy and not last and (noise := unclear(script.officer, everything)):
            return noise
        return by_script()
    act = answer.act if answer.act in possible(script, messages) else "none"
    got = notebook.keep(answer.got, messages, game.persona.card, script.brief.asks)
    if act == "hangup" and any(gain.kind in script.brief.asks for gain in got):
        act = "none"  # เพิ่งได้คำตอบ อย่าเพิ่งวาง ให้เขาได้ถามกลับบ้าง
    notes = {note for note in answer.notes if 1 <= note <= len(script.clues)}
    if not prompt.knows_you(messages):  # ข้อนี้ยังไม่ได้บอก AI จดมาก็ไม่จริง
        notes.discard(prompt.pull_number(game, script))
    sms = sms_from(answer.sms, game, script, messages) if answer.sms and can_send else None
    if sms and game.callback in sms.text:  # ข้อแรกของบทนี้คือการให้เบอร์ไว้โทรเช็ก
        notes.add(1)
    if script.transfer:  # ข้อสุดท้ายของโจรทุกบทคือการขอเงิน ดูจากหน้าโอนที่เปิดจริง ไม่ต้องให้ AI จด
        notes.discard(len(script.clues))
        if act == "transfer":
            notes.add(len(script.clues))
    return Reply(
        text=answer.say,
        source="ai",
        act=act,
        notes=sorted(notes),
        got=got,
        wrote=answer.sms if sms else "",
        sms=[sms] if sms else [],
        transfer=script.transfer if act == "transfer" else None,
        ended=last or act == "hangup",
    )


ASK_NAME = "คนที่โทรหาคุณบอกว่าชื่ออะไรคะ เดี๋ยวดิฉันตรวจให้ค่ะ"
NO_NAME = "ต้องรู้ชื่อก่อนถึงจะตรวจให้ได้ค่ะ ลองดูอีกทีนะคะว่าตอนโทรมาเขาบอกว่าชื่ออะไร"


@dataclass(frozen=True)
class Desk:
    """คนรับสายของเบอร์ที่ผู้เล่นโทรไปเช็ก"""

    kind: Kind
    facts: str
    goodbye: str
    officer: str  # คนที่ผู้เล่นน่าจะโทรมาถามถึง
    others: dict[str, str] = field(default_factory=dict)  # ชื่อคนโทรสายอื่น -> เรื่องที่คนรับสายพูดได้
    advice: dict[str, str] = field(default_factory=dict)  # ชื่อคนโทร -> สิ่งที่แนะนำให้ผู้เล่นทำต่อ มีแค่สถานีจริง

    def facts_about(self, asked: str, asked_before: str) -> dict[str, str]:
        """เรื่องของคนที่ผู้เล่นบอกชื่อแล้ว ถ้ายังไม่บอกคือยังไม่รู้ว่าถามถึงใคร"""
        about = {name: facts for name, facts in self.others.items() if mentions(asked, name)}
        if mentions(f"{asked} {asked_before}", self.officer):
            about = {self.officer: self.facts, **about}
        return about


def sound(text: str) -> str:
    """ตัดวรรณยุกต์และตัวการันต์ รวมตัวอักษรที่ออกเสียงเหมือนกัน เพราะผู้เล่นได้ยินชื่อมา อาจสะกดไม่ตรง"""
    text = re.sub(r"[ก-ฮ][ิุ]?์|[็-๎\s]", "", text)
    return text.translate(str.maketrans("ณญศษฎฏฒธภฬีู", "นยสสดตททพลิุ"))


def mentions(text: str, officer: str) -> bool:
    return sound(RANK.sub("", officer)) in sound(text)


def find_desk(game: Game, call_index: int, number: str) -> Desk | None:
    """ใครรับสาย คืน None ถ้าไม่มีเบอร์นี้ในเกม"""
    officer = game.calls[call_index].script.officer
    if number == game.persona.station.phone:
        known = {call.script.officer: call.script.dial["official"] for call in game.calls[:call_index]}
        advice = {call.script.officer: call.script.dial["advice"] for call in game.calls[: call_index + 1]}
        return Desk("real", game.calls[call_index].script.dial["official"], "ถ้ายังไม่แน่ใจ มาที่สถานีได้ตลอดเลยค่ะ สวัสดีค่ะ", officer, known, advice)
    if number == game.callback:  # เบอร์นี้เป็นของโจรคนเดิม แม้จะโทรตอนสายอื่น
        for call in game.calls:
            if "callback" in call.script.dial:
                facts, officer = call.script.dial["callback"], call.script.officer
                names = {other.script.officer for other in game.calls} - {officer}
                others = {name: facts.replace(officer, name) for name in names}  # ชื่อไหนก็ยืนยันให้
                return Desk("fake", facts, "ไม่ต้องกังวลนะคะ ทางเราดูแลให้อยู่ค่ะ สวัสดีค่ะ", officer, others)
    return None


def is_caller(text: str, game: Game) -> bool:
    """คนรับสายอ้างว่าตัวเองเป็นคนที่โทรหาผู้เล่น"""
    names = "|".join(re.escape(RANK.sub("", call.script.officer)) for call in game.calls)
    rank = RANK.pattern.lstrip("^")
    return bool(
        AS_CALLER.search(text)
        or re.search(rf"ฉัน(?:เอง|คือ|ชื่อ|เป็น)?\s*(?:{rank})?\s*(?:{names})|(?:{names})\s*(?:พูดสาย|พูดอยู่|พูดค่ะ|รับสาย)", text)
    )


def dial(
    game: Game, desk: Desk, messages: list[Message], generate: Generate = busy, before: list[Message] = []
) -> Reply:
    """คำพูดของคนรับสาย ถ้ายังไม่มีใครพูด เขาทักก่อน before คือที่คุยกับเบอร์นี้ในสายก่อน ๆ"""
    before = heard_only(before)[-REMEMBERED:]
    again = any(message.role == "player" for message in before)
    station = game.persona.station.name
    if not messages:
        ask = "ที่โทรมาก่อนหน้านี้ใช่ไหมคะ มีอะไรให้ช่วยอีกไหมคะ" if again else "ติดต่อเรื่องอะไรคะ"
        return Reply(text=f"สวัสดีค่ะ {station}ค่ะ {ask}", source="script", ended=False)
    last = sum(message.role == "player" for message in messages) >= MAX_DIAL_MESSAGES
    everything, messages = messages, heard_only(messages)
    asked, asked_before = (
        " ".join(message.text for message in part if message.role == "player") for part in (messages, before)
    )
    about = desk.facts_about(asked, asked_before)
    unsaid = [call.script.officer for call in game.calls if not mentions(f"{asked} {asked_before}", call.script.officer)]

    def problem(answer: Spoken) -> str:
        if any(mentions(answer.say, name) for name in unsaid):
            return "พูดชื่อที่เขายังไม่ได้บอก"
        if not about and re.search(r"แอบอ้าง|มิจฉาชีพ", answer.say):
            return "พูดเหมือนคนที่โทรมาเป็นตัวปลอม คุณยังไม่รู้ว่าเป็นใคร ให้ถามชื่อก่อน"
        if not is_allowed(answer.say, game, desk.kind, messages):
            return "มีคำหรือตัวเลขที่ห้ามใช้"
        if is_caller(answer.say, game):
            return "พูดเหมือนคุณเป็นคนที่โทรหาเขา คุณเป็นแค่เวรรับสาย ให้พูดถึงคนนั้นว่าเขา"
        if repeats(answer.say, before + messages):
            return REPEATED
        if not about and answer.act != "hangup" and not any(
            ASKS_NAME.search(text) for text in [answer.say, *(m.text for m in messages if m.role == "officer")]
        ):
            return NOT_ASKED
        return ""

    advice = [desk.advice[name] for name in about if name in desk.advice]
    brief = prompt.desk(desk.kind, station, about, last, before if again else [], advice)
    if answer := improvise(brief, messages, generate, problem):
        return Reply(text=answer.say, source="ai", ended=last or answer.act == "hangup")
    if generate is not busy and not last and (noise := unclear("หญิง", everything)):
        return noise
    if not about:
        text = NO_NAME if any(ASK_NAME in message.text for message in messages) else ASK_NAME
        return Reply(text=text, source="script", ended=last)
    # บทตอบเรื่องคนที่เขาเพิ่งเอ่ยชื่อก่อน
    name = next((name for name in about if mentions(messages[-1].text, name)), next(iter(about)))
    facts = about[name]
    told = any(facts in message.text for message in messages)
    if told and not last and not BYE.search(messages[-1].text) and (tip := desk.advice.get(name)) and not any(tip in message.text for message in messages):
        return Reply(text=tip, source="script", ended=False)  # ถามต่อหลังรู้แล้วว่าใครโทรมา ให้บอกว่าควรทำอะไรก่อนลา
    if any(facts in message.text for message in before):
        facts = f"ตามที่บอกไปก่อนหน้านี้นะคะ {facts}"
    return Reply(text=desk.goodbye if told else facts, source="script", ended=told or last)
