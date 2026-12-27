"""สมุดจดของคนโทร AI คิดว่าผู้เล่นบอกอะไรไปแล้ว ส่วนไฟล์นี้ยืนยันว่าเลขที่ AI จดตรงกับบัตรไหม

AI เข้าใจเจตนาและเลขที่แบ่งบอกหลายข้อความ ซึ่ง leak_checker ดูทีละข้อความจึงไม่เห็น
แต่ AI เห็นเลขยาวแค่จำนวนหลัก จึงบอกเองไม่ได้ว่าเลขถูกหรือผิด
"""

import re

from app.leak_checker import find_leaks, normalize_digits
from app.models import Card, Gain, Idea, Message

WINDOW = 4  # เลขชุดเดียวแบ่งบอกได้ไม่เกินกี่ข้อความติดกัน
MAX_DETAIL = 60
NAMES = {"national_id": "เลขบัตร", "bank_account": "เลขบัญชี", "otp": "รหัส"}
BAD = re.compile(r"https?:|www\.|\bAI\b|ผู้เล่น|ในเกม|ใบบท|[^\W\d_A-Za-zก-๛]|\ufffd")  # คำที่ทำให้รู้ว่าเป็นเกม หรืออักษรภาษาอื่น


def digits(text: str) -> str:
    return "".join(re.findall(r"\d", normalize_digits(text)))


def said_by_player(messages: list[Message]) -> list[str]:
    return [message.text for message in messages if message.role == "player"]


def noted(name: str, messages: list[Message]) -> bool:
    return any(gain.kind == name for message in messages for gain in message.got)


def pieces(name: str, messages: list[Message], card: Card) -> list[str]:
    """ข้อความที่ต่อกันแล้วได้เลขจริง เมื่อ AI จดว่าได้เลขนั้นครบแล้ว ว่างคือ AI ไม่ได้จด หรือเลขไม่ตรง"""
    if not noted(name, messages):
        return []
    texts = [text for text in said_by_player(messages) if digits(text)]
    for size in range(1, WINDOW + 1):
        for start in range(len(texts) - size + 1):
            window = texts[start : start + size]
            if getattr(card, name) in "".join(map(digits, window)):
                return window
    return []


def usable(name: str, messages: list[Message], card: Card) -> bool:
    """คนโทรได้เลขจริงไปแล้ว ไม่ว่าโค้ดเห็นเอง หรือ AI จดแล้วโค้ดยืนยันได้"""
    return any(name in find_leaks(text, card) for text in said_by_player(messages)) or bool(pieces(name, messages, card))


def complete(length: int, texts: list[str]) -> bool:
    """ประโยคล่าสุด หรือหลายประโยคติดกันรวมกัน มีเลขครบจำนวนหลัก"""
    counts = [len(digits(text)) for text in texts if digits(text)][-WINDOW:]
    return bool(counts) and (counts[-1] >= length or any(sum(counts[-size:]) == length for size in range(2, WINDOW + 1)))


def keep(gains: list[Idea], messages: list[Message], card: Card, asks: list[str] = []) -> list[Gain]:
    """ที่ AI เพิ่งจด ตัดข้อที่จดไปแล้วออก ถ้าจดว่าได้เลขครบทั้งที่ยังบอกไม่ครบหลัก ให้เป็นแค่บางส่วน

    asks คือเรื่องคดีที่คนโทรคนนี้ต้องถาม เรื่องคดีข้ออื่นจดเป็นเรื่องทั่วไป
    """
    before = {(gain.kind, gain.detail) for message in messages for gain in message.got}
    kept = []
    for gain in gains:
        detail = " ".join(gain.detail.replace("[", "").replace("]", "").split())
        kind = gain.kind if gain.kind in NAMES or gain.kind in asks else "other"
        if kind in NAMES and not complete(len(getattr(card, kind)), said_by_player(messages)):
            kind, detail = "other", f"{NAMES[kind]}บางส่วน"
        if kind in NAMES and noted(kind, messages) and usable(kind, messages, card):
            continue
        if kind not in NAMES and (not re.search(r"[ก-๛]" if kind == "other" else r"[ก-๛\d]", detail) or len(detail) > MAX_DETAIL or BAD.search(detail)):
            continue
        if (kind, detail) not in before:
            before.add((kind, detail))
            kept.append(Gain(kind=kind, detail=detail[:MAX_DETAIL]))
    return kept[:5]
