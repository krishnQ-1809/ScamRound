"""แอปค้นหาในมือถือ ผลทั้งหมดแต่งขึ้น และไม่บอกตรง ๆ ว่าสายไหนปลอม"""

import re

from app.models import Found, Game
from app.officer import RANK

THAI_DIGITS = str.maketrans("๐๑๒๓๔๕๖๗๘๙", "0123456789")
ANY_RANK = re.compile(RANK.pattern.lstrip("^"))
CALLERS = "เบอร์นี้ใครโทร.example"
ADVICE = "รู้ทันภัยออนไลน์.example"

# เจอคำไหนก่อน ได้บทความนั้น
ARTICLES = [
    (r"otp|รหัส", "รหัส OTP คืออะไร บอกใครได้บ้าง", "ใช้ยืนยันว่าคุณเป็นคนโอนเงินหรือเข้าบัญชีเอง บอกใครไปก็เท่ากับให้เขาทำแทนคุณได้"),
    (r"เลขบัตร|เลขบัญชี", "บอกเลขบัตรหรือเลขบัญชีทางโทรศัพท์ได้ไหม", "เลขบัตรใช้แอบอ้างเป็นคุณได้ เลขบัญชีทำให้เรื่องที่หลอกดูน่าเชื่อขึ้น ถ้าเป็นเรื่องคดี เอาไปให้ดูที่สถานีเองได้"),
    (r"1441|อายัด|โดนโกง|โดนหลอก|แจ้งความ", "โอนเงินให้มิจฉาชีพไปแล้ว ต้องทำอะไร", "โทร 1441 หรือธนาคารของคุณทันที ให้ช่วยระงับบัญชีปลายทาง ยิ่งแจ้งเร็วยิ่งมีโอกาส"),
    (r"ฟอกเงิน|บัญชีม้า|หมายจับ|หมายเรียก", "มีคนโทรมาบอกว่าคุณพัวพันคดี", "หน่วยงานรัฐไม่โทรมากล่าวหาว่าทำผิด ถ้ามีคดีจริงจะมีหมายเรียกเป็นหนังสือ"),
    (r"โอน|เงินคืน|ค่าดำเนินการ|ค่าธรรมเนียม|ประกัน", "จะได้เงินคืน ต้องจ่ายก่อนไหม", "ใครให้โอนเงินก่อนถึงจะได้เงินคืน ให้สงสัยไว้ก่อน แล้วถามสถานีจากเบอร์ที่หาเอง"),
    (r"ตำรวจ|มิจฉาชีพ|แก๊งคอล", "ตำรวจโทรมา รู้ได้ยังไงว่าตัวจริง", "วางสายก่อน แล้วโทรกลับเบอร์สถานีที่หาเอง อย่าใช้เบอร์ที่คนโทรให้มา"),
]


def about_number(game: Game, digits: str) -> list[Found]:
    """เบอร์ที่คนโทรใช้ โจรบางคนเพิ่งเปลี่ยนเบอร์ จึงค้นไม่เจอเหมือนตำรวจจริง"""
    number = f"0X-XXX-{digits}"
    for call in game.calls:
        reported = call.script.id == "fake_laundering" or (call.script.id == "fake_refund" and int(digits) % 2 == 0)
        if call.script.caller == number and reported:
            text = "มีคนแจ้งไว้ 3 ครั้ง บอกว่าอ้างเป็นตำรวจ แล้วขอให้โอนเงิน"
            return [Found(title=f"{number} ใครโทรมา", site=CALLERS, text=text)]
    return []


def find(game: Game, query: str) -> list[Found]:
    text = query.translate(THAI_DIGITS).strip().lower()
    station = game.persona.station
    if (digits := re.search(r"(\d{4})\D*$", text)) and digits[1] != "1441":
        return [Found(official=True)] if station.phone.endswith(digits[1]) else about_number(game, digits[1])
    for call in game.calls:
        name = RANK.sub("", call.script.officer)
        if name in text:
            # คนที่โจรแอบอ้างอาจมีตัวจริง ชื่อเจอในเว็บจึงไม่ได้ยืนยันคนโทร
            if call.script.kind == "fake" and call.script.id != "fake_callback":
                return []
            about = f"{call.script.officer} มีชื่ออยู่ในรายชื่อ หน้านี้ไม่ได้บอกว่าเขาโทรหาใครบ้าง"
            return [Found(title=f"รายชื่อเจ้าหน้าที่ {station.name}", site=station.site, text=about)]
    if ANY_RANK.search(text):
        return []
    if len(text) > 2 and (text in station.name.lower() or re.search(r"สภ\.|สถานี|โรงพัก", text)):
        return [Found(official=True)]
    return [Found(title=title, site=ADVICE, text=body) for words, title, body in ARTICLES if re.search(words, text)][:3]
