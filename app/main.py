"""API ของเกม และเสิร์ฟหน้าเว็บ"""

import os
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, HTTPException, Request
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app import games, gemini, officer, search, summary
from app.limits import Limiter
from app.models import MAX_MESSAGES, CallRecord, Found, Game, Message, Reply, Summary

app = FastAPI(title="ScamDrill", docs_url=None, redoc_url=None)
key = os.environ.get("GEMINI_API_KEY")
generate = gemini.with_spare(
    gemini.make_generate(key, os.environ.get("GEMINI_MODEL") or gemini.MODEL),
    gemini.make_generate(key, os.environ.get("GEMINI_SPARE_MODEL") or gemini.SPARE),
)
limiter = Limiter(per_ip=60, window=600, per_day=int(os.environ.get("AI_DAILY_LIMIT") or 200))


class GameRequest(BaseModel):
    character: str


class ChatRequest(BaseModel):
    game_id: str
    call_index: int
    messages: Annotated[list[Message], Field(min_length=1, max_length=MAX_MESSAGES)]
    ai: bool = False  # ผู้เล่นต้องเลือกเอง


class DialRequest(BaseModel):
    game_id: str
    call_index: int
    number: str
    messages: Annotated[list[Message], Field(max_length=MAX_MESSAGES)] = []  # ว่างคือเพิ่งโทรติด
    before: Annotated[list[Message], Field(max_length=MAX_MESSAGES)] = []  # ที่คุยกับเบอร์นี้ในสายก่อน ๆ
    ai: bool = False


class SearchRequest(BaseModel):
    game_id: str
    query: Annotated[str, Field(min_length=1, max_length=60)]


class SummaryRequest(BaseModel):
    game_id: str
    records: Annotated[list[CallRecord], Field(max_length=3)]


def found(game: Game | None) -> Game:
    if game is None:
        raise HTTPException(404, "ไม่พบเกมนี้")
    return game


def address(http: Request) -> str:
    """IP ที่ตัวกลางเติมให้อยู่ขวาสุด ค่าทางซ้ายผู้ใช้ปลอมได้"""
    forwarded = http.headers.get("x-forwarded-for", "").split(",")[-1].strip()
    return forwarded or (http.client.host if http.client else "")


def check_call(game: Game, call_index: int) -> None:
    if not 0 <= call_index < len(game.calls):
        raise HTTPException(422, "ไม่มีสายนี้")


def speaker(http: Request, ai: bool) -> officer.Generate | None:
    """None คือผู้เล่นเลือกคุยตามบท"""
    if not ai:
        return None
    return generate if generate and limiter.allow(address(http)) else officer.busy


def check_messages(messages: list[Message], limit: int) -> None:
    texts = [message.text for message in messages if message.role == "player"]
    if messages[-1].role != "player":
        raise HTTPException(422, "ข้อความสุดท้ายต้องเป็นของผู้เล่น")
    if len(texts) > limit:
        raise HTTPException(422, "ส่งข้อความครบแล้ว")
    if any(not text.strip() or len(text) > officer.MAX_MESSAGE_LENGTH for text in texts):
        raise HTTPException(422, "ข้อความว่างหรือยาวเกินไป")


@app.middleware("http")
async def add_headers(request, call_next):
    response = await call_next(request)
    response.headers["Content-Security-Policy"] = "default-src 'self'"
    response.headers["X-Content-Type-Options"] = "nosniff"
    # ให้เบราว์เซอร์ถามก่อนใช้ไฟล์ที่จำไว้ ไม่งั้นหลังอัปเดตจะได้ไฟล์เก่าปนใหม่
    response.headers["Cache-Control"] = "no-cache"
    return response


@app.get("/healthz")
def healthz() -> dict:
    return {"ok": True}


@app.get("/api/options")
def options() -> dict:
    """มี AI ให้เลือกไหม"""
    return {"ai": generate is not None}


@app.get("/api/characters")
def characters(skip: str = "") -> list[dict]:
    """ตัวละครที่สุ่มมาให้เลือกรอบนี้"""
    return [
        {
            **person.model_dump(include={"id", "nick", "age", "job", "line", "profile"}),
            "card": {"name": person.card.name, "national_id": person.card.national_id},
        }
        for person in games.random_cast(skip)
    ]


@app.post("/api/game")
def new_game(request: GameRequest) -> dict:
    """ส่งเฉพาะสิ่งที่ผู้เล่นเห็นได้ ห้ามส่งเฉลย"""
    game = found(games.random_game(request.character))
    return {
        "game_id": game.id,
        "phone": game.persona.model_dump(exclude={"hook", "fee", "call_name", "you", "pulls"}),
        "calls": [
            {"caller": call.script.caller, "opener": call.script.opener, "officer": call.script.officer} for call in game.calls
        ],
    }


@app.post("/api/chat")
def chat(request: ChatRequest, http: Request) -> Reply:
    game = found(games.find_game(request.game_id))
    check_call(game, request.call_index)
    check_messages(request.messages, officer.MAX_AI_MESSAGES if request.ai else officer.MAX_PLAYER_MESSAGES)
    return officer.reply(game, request.call_index, request.messages, speaker(http, request.ai))


@app.post("/api/dial")
def dial(request: DialRequest, http: Request) -> Reply:
    """โทรออกไปเช็ก ครั้งแรกส่งบทสนทนาว่างมาเพื่อฟังคำทักทาย"""
    game = found(games.find_game(request.game_id))
    check_call(game, request.call_index)
    desk = officer.find_desk(game, request.call_index, request.number)
    if desk is None:
        raise HTTPException(404, "ไม่มีเบอร์นี้")
    if any(m.role == "player" and len(m.text) > officer.MAX_MESSAGE_LENGTH for m in request.before):
        raise HTTPException(422, "ข้อความยาวเกินไป")
    if not request.messages:
        return officer.dial(game, desk, [], before=request.before)
    check_messages(request.messages, officer.MAX_DIAL_MESSAGES)
    return officer.dial(game, desk, request.messages, speaker(http, request.ai), request.before)


@app.post("/api/search")
def look_up(request: SearchRequest) -> list[Found]:
    return search.find(found(games.find_game(request.game_id)), request.query)


@app.post("/api/summary")
def finish(request: SummaryRequest) -> Summary:
    game = found(games.find_game(request.game_id))
    if len(request.records) != len(game.calls):
        raise HTTPException(422, "ต้องส่งผลครบทุกสาย")
    return summary.build(game, request.records)


app.mount("/", StaticFiles(directory=Path(__file__).parent / "static", html=True))
