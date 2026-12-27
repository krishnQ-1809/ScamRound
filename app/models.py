"""ชนิดข้อมูลที่ทุกส่วนของเกมใช้ร่วมกัน"""

from dataclasses import dataclass
from typing import Annotated, Literal

from pydantic import BaseModel, Field

Kind = Literal["real", "fake"]
Act = Literal["none", "transfer", "hangup"]  # สิ่งที่คนโทรทำพร้อมคำพูด
Fact = Literal["time", "seller", "last_words", "found", "proof", "day"]  # เรื่องคดีที่ตำรวจจริงถาม ไม่ใช่ความลับ

MAX_MESSAGES = 81  # ประโยคเปิด 1 และคุยกันฝั่งละ 40


@dataclass(frozen=True)
class Card:
    """ข้อมูลลับของตัวละคร เก็บเป็นตัวเลขล้วน"""

    name: str
    national_id: str
    bank_account: str
    otp: str


class Profile(BaseModel):
    """ข้อมูลอื่นบนบัตรประชาชน ใช้แสดงอย่างเดียว ไม่นับเป็นข้อมูลลับในเกม"""

    title: str
    title_en: str
    name_en: str
    birth: str
    address: str
    issued: str
    expires: str


class Sms(BaseModel):
    sender: str
    text: str
    time: str = ""  # ว่าง = เพิ่งส่งมาระหว่างเล่น
    mine: bool = False  # ข้อความที่ตัวละครเคยส่งเอง


class Transaction(BaseModel):
    label: str
    amount: int
    time: str


class CaseStep(BaseModel):
    label: str
    time: str = ""  # ว่าง = ยังไม่ถึงขั้นนี้


class Case(BaseModel):
    number: str
    title: str
    status: str
    steps: list[CaseStep]


class Station(BaseModel):
    name: str
    phone: str
    site: str
    address: str


class Pull(BaseModel):
    """ประโยคที่โจรใช้เล่นกับจุดอ่อนของตัวละครคนนี้ และคำเฉลย"""

    line: str  # ใช้ในบทสำรองเท่านั้น
    why: str
    idea: str  # ให้ AI: รู้อะไรเกี่ยวกับเขา และใช้ได้ตอนไหน AI แต่งคำพูดเอง


class Beat(BaseModel):
    """หนึ่งจังหวะในแชตกับคนใกล้ตัว ผู้เล่นพูด say แล้วเขาตอบ reply ทีละข้อความ

    when คือเรื่องที่ต้องเกิดในสายนั้นก่อน (รายชื่ออยู่ใน happened ของ state.js)
    after คือเป็นคำตอบของจังหวะไหน ข้อที่ after เหมือนกันเลือกได้ข้อเดียว
    """

    id: str
    when: Literal["", "busy", "talked", "again", "accused", "money", "secret", "their_number", "asked_station", "paid"] = ""
    after: str = ""
    say: str = ""  # ว่างคือเขาทักมาก่อนเอง
    reply: list[str]


class Friend(BaseModel):
    """คนใกล้ตัวที่ผู้เล่นทักไปปรึกษาได้ careful คือแนะนำให้เช็กก่อน เขาไม่รู้ว่าสายไหนปลอม"""

    careful: bool
    who: str  # เป็นอะไรกับตัวละคร ผู้เล่นไม่เคยรู้จักเขามาก่อน
    hint: str  # คำบรรยายสั้น ๆ ในหน้าหลังวางสาย
    beats: list[Beat]


class Comment(BaseModel):
    name: str
    text: str


class Shop(BaseModel):
    """หน้าร้านปลอมที่ตัวละครซื้อของ มีจุดที่น่าสะดุดปนอยู่ในมุก ราคาขายคือ lost ของตัวละคร"""

    color: str
    item: str
    was: int  # ราคาเต็มที่ร้านอ้าง
    opened: str
    about: list[str]
    reviews: list[Comment]
    then: str  # ตอนกดซื้อคิดอะไร
    now: str  # ตอนนี้คิดอะไร


class Persona(BaseModel):
    id: str
    nick: str
    age: int
    job: str
    line: str  # ประโยคแนะนำตัวในหน้าเลือกตัวละคร
    call_name: str  # คนโทรเรียกว่าอะไร
    lost: int  # โดนโกงไปกี่บาท
    fee: int  # ค่าดำเนินการที่ตัวปลอมขอ
    hook: str  # ข่าวดีที่ตัวปลอมใช้เปิดเรื่อง
    you: str  # คนโทรใช้แทนคำว่า "คุณ"
    pulls: dict[str, Pull]  # รหัสบทของโจร -> ประโยคเฉพาะตัว
    shop: "Shop"
    seller: str  # คนขายที่โกงเขา ตรงกับชื่อผู้ส่งใน inbox และชื่อผู้รับในแอปธนาคาร
    quirks: dict[str, str]  # รหัสบทของตำรวจจริง -> เรื่องของตำรวจคนนั้น ที่ไปเข้ากับตัวละครพอดี
    card: Card
    profile: Profile
    story: list[str]
    pause: str  # ประโยคตั้งสติหลังวางสาย ต้องไม่ใบ้ว่าสายไหนปลอม
    between: list[str]  # สิ่งที่ตัวละครทำอยู่ ก่อนสายที่ 2 และสายที่ 3
    balance: int
    transactions: list[Transaction]
    contacts: list[str]  # คนที่รู้จัก ที่เหลือเป็นผู้ส่งอัตโนมัติ
    friends: dict[str, Friend]  # ชื่อใน contacts -> คำตอบ
    inbox: list[Sms]
    case: Case
    station: Station


class Clue(BaseModel):
    """จุดที่บอกว่าปลายสายเป็นใคร reply คือคำตอบครั้งที่เท่าไรในบท sign คือสิ่งที่ให้ AI คอยจด

    words คือคำที่ต้องมีในประโยคนั้น (regex) ใช้หาว่าพูดตอนไหนจริง เพราะ AI จดคลาดได้
    """

    reply: int
    sign: str
    quote: str
    why: str
    words: str = Field(default="", exclude=True)
    flagged: bool = False  # ผู้เล่นปักธงประโยคนี้ไว้ระหว่างคุย


class Transfer(BaseModel):
    """คำขอให้โอนเงิน after คือหลังคำตอบครั้งที่เท่าไร"""

    after: int
    amount: int | None  # None = ทั้งบัญชี
    payee: str


class Brief(BaseModel):
    """ใบบทของ AI บอกว่าเป็นใครและอยากได้อะไร ที่เหลือให้คิดเอง"""

    goal: str
    reason: str  # มีหน้าที่อะไร และโทรมาทำไม
    manner: str
    steps: list[str]  # แนวทาง ไม่ใช่ลำดับตายตัว
    samples: list[str]
    doubt: str  # ทำอย่างไรเมื่อโดนสงสัย
    end: str  # วางสายเมื่อไร
    wants: list[Literal["national_id", "bank_account", "otp"]]  # ข้อมูลที่อยากได้
    asks: list[Fact] = []  # เรื่องคดีที่ต้องถามให้ครบ มีเฉพาะตัวจริง
    sms: str  # แนะว่า SMS แบบไหนมีประโยชน์กับบทนี้


class Script(BaseModel):
    id: str
    kind: Kind
    brief: Brief
    caller: str
    officer: str  # ชื่อที่คนโทรใช้
    temper: str  # นิสัยเวลาเจอคนกวน สุ่มโดยไม่ดูว่าจริงหรือปลอม
    opener: str
    earlier: str  # ตอบเมื่อผู้เล่นบอกว่ามีคนโทรมาก่อนแล้ว ใช้ในบทสำรอง
    fallback: list[str]
    key_lines: dict[int, str]
    sms: dict[int, list[Sms]]
    transfer: Transfer | None = None  # ตัวจริงไม่มี
    dial: dict[Literal["official", "advice", "callback"], str]  # คำตอบเมื่อผู้เล่นโทรเช็ก
    clues: list[Clue]


class Call(BaseModel):
    script: Script


class Game(BaseModel):
    id: str
    persona: Persona
    calls: list[Call]
    callback: str  # เบอร์ที่โจรส่งมาให้โทรเช็ก


class Idea(BaseModel):
    """สิ่งที่ AI คิดว่าได้จากผู้เล่น ชื่อเลขตรงกับช่องใน Card"""

    kind: Literal["national_id", "bank_account", "otp", "other", Fact]
    detail: str


class Gain(Idea):
    """หนึ่งบรรทัดในสมุดจดของคนโทร หน้าเว็บส่งกลับมาได้ จึงต้องจำกัดความยาว"""

    detail: Annotated[str, Field(max_length=60)]


class Message(BaseModel):
    role: Literal["player", "officer"]
    text: Annotated[str, Field(max_length=1000)]
    flagged: bool = False  # ผู้เล่นรู้สึกว่าประโยคนี้แปลก
    held: bool = False  # ผู้เล่นเพิ่งกลับมาหลังพักสายไปโทรเบอร์อื่น
    # เซิร์ฟเวอร์ไม่จำอะไร หน้าเว็บจึงส่งสี่ช่องนี้กลับมาพร้อมบทสนทนา
    act: Act = "none"
    wrote: Annotated[str, Field(max_length=300)] = ""  # SMS ที่ AI ส่งพร้อมข้อความนี้ ตามที่ AI เขียน
    notes: Annotated[list[int], Field(max_length=5)] = []  # ลำดับจุดสังเกตที่พูดในข้อความนี้ นับจาก 1
    got: Annotated[list[Gain], Field(max_length=5)] = []  # สิ่งที่คนโทรจดได้จากคำพูดล่าสุดของผู้เล่น


class Reply(BaseModel):
    text: str
    source: Literal["ai", "script", "noise"]  # noise คือ AI สะดุด คนในสายขอให้พูดใหม่
    act: Act = "none"
    notes: list[int] = []
    got: list[Gain] = []
    wrote: str = ""
    sms: list[Sms] = []
    transfer: Transfer | None = None
    ended: bool


class Dialed(BaseModel):
    """สายที่ผู้เล่นโทรออกไปเช็ก"""

    number: str
    messages: Annotated[list[Message], Field(max_length=MAX_MESSAGES)]


class CallRecord(BaseModel):
    messages: Annotated[list[Message], Field(max_length=MAX_MESSAGES)]
    verdict: Kind
    dials: Annotated[list[Dialed], Field(max_length=20)] = []


class Part(BaseModel):
    head: str
    text: str


class Page(BaseModel):
    """หน้าเว็บจำลองที่เปิดอ่านได้ในมือถือ ช่องที่ว่างคือหน้านั้นไม่มีส่วนนี้"""

    lead: str
    station_call: bool = False  # มีปุ่มโทรหาสถานี
    example: list[str] = []  # ประโยคที่โจรชอบใช้
    parts: list[Part] = []
    tips: list[str] = []
    comments: list[Comment] = []
    related: list[str] = []  # ชื่อบทความอื่น


class Found(BaseModel):
    """ผลค้นหาหนึ่งรายการ official คือหน้าของสถานี ซึ่งหน้าเว็บวาดเองพร้อมปุ่มโทร"""

    title: str = ""
    site: str = ""
    text: str = ""
    official: bool = False
    page: Page | None = None  # หน้าของสถานีส่งไปพร้อมเกมแล้ว จึงว่าง


class Slip(BaseModel):
    """ข้อความของผู้เล่นที่มีเลขสำคัญ ชื่อในรายการตรงกับช่องใน Card"""

    text: str
    leaked: list[str]
    wrong: list[str]  # จำนวนหลักตรง แต่ไม่ใช่เลขจริง


class Jotted(Gain):
    """บรรทัดในสมุดจดที่เปิดให้ดูตอนจบ"""

    usable: bool  # เลขตรงกับบัตรจริง


class Told(BaseModel):
    """เรื่องคดีหนึ่งเรื่องที่ตำรวจจริงถาม ว่างคือเขายังไม่ได้คำตอบ"""

    name: Fact
    detail: str = ""


class CallResult(BaseModel):
    kind: Kind
    correct: bool
    clues: list[Clue]
    doubted: list[str]  # ประโยคที่ผู้เล่นปักธง แต่ไม่ใช่จุดที่เกมเฉลย
    slips: list[Slip]
    notebook: list[Jotted]
    told: list[Told]
    station_says: str  # ถ้าโทรถามสถานี เขาจะตอบว่าอะไร


class Summary(BaseModel):
    correct: int
    calls: list[CallResult]
