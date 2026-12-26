"""แอปค้นหาในมือถือ ผลทั้งหมดแต่งขึ้น และไม่บอกตรง ๆ ว่าสายไหนปลอม"""

import json
import re

from app.games import CONTENT
from app.models import Found, Game, Page
from app.officer import RANK

THAI_DIGITS = str.maketrans("๐๑๒๓๔๕๖๗๘๙", "0123456789")
ANY_RANK = re.compile(RANK.pattern.lstrip("^"))
CALLERS = "เบอร์นี้ใครโทร.example"
ADVICE = "รู้ทันภัยออนไลน์.example"

SITES = json.loads((CONTENT / "websites.json").read_text(encoding="utf-8"))
STATION = Page(**SITES["station"])
# เจอคำไหนก่อน ได้บทความนั้น
ARTICLES = [(item["words"], Found(site=ADVICE, **{key: item[key] for key in ("title", "text", "page")})) for item in SITES["articles"]]


def about_number(game: Game, digits: str) -> list[Found]:
    """เบอร์ที่คนโทรใช้ โจรบางคนเพิ่งเปลี่ยนเบอร์ จึงค้นไม่เจอเหมือนตำรวจจริง"""
    number = f"0X-XXX-{digits}"
    for call in game.calls:
        reported = call.script.id == "fake_laundering" or (call.script.id == "fake_refund" and int(digits) % 2 == 0)
        if call.script.caller == number and reported:
            page = Page(**SITES["reports"])
            return [Found(title=f"{number} ใครโทรมา", site=CALLERS, text=page.lead, page=page)]
    return []


def find(game: Game, query: str) -> list[Found]:
    text = query.translate(THAI_DIGITS).strip().lower()
    station = game.persona.station
    if exact := [found for _, found in ARTICLES if found.title.lower() == text]:  # กดลิงก์จากบทความอื่น
        return exact
    if (digits := re.search(r"(\d{4})\D*$", text)) and digits[1] != "1441":
        return [Found(official=True)] if station.phone.endswith(digits[1]) else about_number(game, digits[1])
    for call in game.calls:
        name = RANK.sub("", call.script.officer)
        if name in text:
            # คนที่โจรแอบอ้างอาจมีตัวจริง ชื่อเจอในเว็บจึงไม่ได้ยืนยันคนโทร
            if call.script.kind == "fake" and call.script.id != "fake_callback":
                return []
            about = f"{call.script.officer} มีชื่ออยู่ในรายชื่อ หน้านี้ไม่ได้บอกว่าเขาโทรหาใครบ้าง"
            page = Page(**SITES["officer"])
            page.lead = page.lead.format(officer=call.script.officer, station=station.name)
            return [Found(title=f"รายชื่อเจ้าหน้าที่ {station.name}", site=station.site, text=about, page=page)]
    if ANY_RANK.search(text):
        return []
    if len(text) > 2 and (text in station.name.lower() or re.search(r"สภ\.|สถานี|โรงพัก", text)):
        return [Found(official=True)]
    return [found for words, found in ARTICLES if re.search(words, text)][:3]
