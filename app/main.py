"""API ของเกม และเสิร์ฟหน้าเว็บ"""

from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app import officer, summary
from app.games import ALL_GAMES, random_cast
from app.models import CallRecord, Game, Message, Reply, Summary

app = FastAPI(title="ScamDrill", docs_url=None, redoc_url=None)


class GameRequest(BaseModel):
    character: str


class ChatRequest(BaseModel):
    game_id: str
    call_index: int
    messages: Annotated[list[Message], Field(min_length=1, max_length=14)]


class SummaryRequest(BaseModel):
    game_id: str
    records: Annotated[list[CallRecord], Field(max_length=3)]


def find_game(game_id: str) -> Game:
    game = ALL_GAMES.get(game_id)
    if game is None:
        raise HTTPException(404, "ไม่พบเกมนี้")
    return game


def check_messages(messages: list[Message]) -> None:
    texts = [message.text for message in messages if message.role == "player"]
    if messages[-1].role != "player":
        raise HTTPException(422, "ข้อความสุดท้ายต้องเป็นของผู้เล่น")
    if len(texts) > officer.MAX_PLAYER_MESSAGES:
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


@app.get("/api/characters")
def characters(skip: str = "") -> list[dict]:
    """ตัวละครที่สุ่มมาให้เลือกรอบนี้"""
    return [
        {
            **person.model_dump(include={"id", "nick", "age", "job", "line", "profile"}),
            "card": {"name": person.card.name, "national_id": person.card.national_id},
        }
        for person in random_cast(skip)
    ]


@app.post("/api/game")
def new_game(request: GameRequest) -> dict:
    """ส่งเฉพาะสิ่งที่ผู้เล่นเห็นได้ ห้ามส่งเฉลย"""
    game = find_game(request.character)
    return {
        "game_id": game.id,
        "phone": game.persona.model_dump(exclude={"hook", "fee", "call_name"}),
        "calls": [
            {"caller": call.script.caller, "opener": call.script.opener} for call in game.calls
        ],
    }


@app.post("/api/chat")
def chat(request: ChatRequest) -> Reply:
    game = find_game(request.game_id)
    if not 0 <= request.call_index < len(game.calls):
        raise HTTPException(422, "ไม่มีสายนี้")
    check_messages(request.messages)
    return officer.reply(game, request.call_index, request.messages)


@app.post("/api/summary")
def finish(request: SummaryRequest) -> Summary:
    game = find_game(request.game_id)
    if len(request.records) != len(game.calls):
        raise HTTPException(422, "ต้องส่งผลครบทุกสาย")
    return summary.build(game, request.records)


app.mount("/", StaticFiles(directory=Path(__file__).parent / "static", html=True))
