"""ชนิดข้อมูลที่ทุกส่วนของเกมใช้ร่วมกัน"""

from dataclasses import dataclass
from typing import Annotated, Literal

from pydantic import BaseModel, Field

Kind = Literal["real", "fake"]


@dataclass(frozen=True)
class Card:
    """ข้อมูลลับของตัวละคร เก็บเป็นตัวเลขล้วน"""

    name: str
    national_id: str
    bank_account: str
    otp: str


class Sms(BaseModel):
    sender: str
    text: str


class Transaction(BaseModel):
    label: str
    amount: int


class Case(BaseModel):
    number: str
    title: str
    status: str


class Station(BaseModel):
    name: str
    phone: str


class Persona(BaseModel):
    id: str
    card: Card
    story: list[str]
    balance: int
    transactions: list[Transaction]
    inbox: list[Sms]
    case: Case
    station: Station


class Clue(BaseModel):
    """ประโยคที่บอกว่าปลายสายเป็นใคร reply คือคำตอบครั้งที่เท่าไร"""

    reply: int
    quote: str
    why: str


class Script(BaseModel):
    id: str
    kind: Kind
    caller: str
    opener: str
    fallback: list[str]
    key_lines: dict[int, str]
    sms: dict[int, list[Sms]]
    clues: list[Clue]


class Call(BaseModel):
    script: Script


class Game(BaseModel):
    id: str
    persona: Persona
    calls: list[Call]


class Message(BaseModel):
    role: Literal["player", "officer"]
    text: Annotated[str, Field(max_length=1000)]


class Reply(BaseModel):
    text: str
    source: Literal["ai", "script"]
    sms: list[Sms]
    ended: bool


class CallRecord(BaseModel):
    messages: Annotated[list[Message], Field(max_length=14)]
    verdict: Kind


class CallResult(BaseModel):
    kind: Kind
    correct: bool
    clues: list[Clue]


class Summary(BaseModel):
    correct: int
    calls: list[CallResult]
    leaks_checked: bool
