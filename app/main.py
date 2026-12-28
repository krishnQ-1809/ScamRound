"""API ของเกม และเสิร์ฟหน้าเว็บ"""

import os
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app import counter, games, gemini, officer, search, summary
from app.limits import Limiter
from app.models import MAX_MESSAGES, CallRecord, Found, Game, Message, Reply, Summary

app = FastAPI(title="ScamRound", docs_url=None, redoc_url=None)
key = os.environ.get("GEMINI_API_KEY")
generate = gemini.with_spare(
    gemini.make_generate(key, os.environ.get("GEMINI_MODEL") or gemini.MODEL),
    gemini.make_generate(key, os.environ.get("GEMINI_SPARE_MODEL") or gemini.SPARE),
)
limiter = Limiter(per_ip=60, window=600, per_day=int(os.environ.get("AI_DAILY_LIMIT") or 200))
count_limiter = Limiter(per_ip=60, window=600, per_day=5000)  # กันคนยิงให้ยอดพุ่งหรือโควตาหมด เกินแล้วเล่นได้แต่ไม่นับ


class GameRequest(BaseModel):
    character: str
    first: bool = False  # เครื่องนี้ยังไม่เคยเล่น


class ChatRequest(BaseModel):
    game_id: str
    call_index: int
    messages: Annotated[list[Message], Field(min_length=1, max_length=MAX_MESSAGES)]


class DialRequest(BaseModel):
    game_id: str
    call_index: int
    number: str
    messages: Annotated[list[Message], Field(max_length=MAX_MESSAGES)] = []  # ว่างคือเพิ่งโทรติด
    before: Annotated[list[Message], Field(max_length=MAX_MESSAGES)] = []  # ที่คุยกับเบอร์นี้ในสายก่อน ๆ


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


def speaker(http: Request) -> officer.Generate:
    """AI ที่จะพูด ถ้าไม่มีคีย์หรือเกินโควตา เกมหยิบบทสำรองแทน"""
    return generate if generate and limiter.allow(address(http)) else officer.busy


def count(http: Request, *names: str) -> None:
    if counter.count is not counter.ignore and count_limiter.allow(address(http)):
        counter.count(*names)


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
def new_game(request: GameRequest, http: Request) -> dict:
    """ส่งเฉพาะสิ่งที่ผู้เล่นเห็นได้ ห้ามส่งเฉลย"""
    game = found(games.random_game(request.character))
    count(http, "started", *(["players"] if request.first else []))
    return {
        "game_id": game.id,
        "phone": {**game.persona.model_dump(exclude={"hook", "fee", "call_name", "you", "pulls", "quirks"}), "website": search.STATION, "today": games.TODAY},
        "calls": [
            {"caller": call.script.caller, "opener": call.script.opener, "officer": call.script.officer} for call in game.calls
        ],
    }


@app.post("/api/chat")
def chat(request: ChatRequest, http: Request) -> Reply:
    game = found(games.find_game(request.game_id))
    check_call(game, request.call_index)
    check_messages(request.messages, officer.MAX_PLAYER_MESSAGES)
    return officer.reply(game, request.call_index, request.messages, speaker(http))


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
    return officer.dial(game, desk, request.messages, speaker(http), request.before)


@app.post("/api/search")
def look_up(request: SearchRequest) -> list[Found]:
    return search.find(found(games.find_game(request.game_id)), request.query)


@app.post("/api/summary")
def finish(request: SummaryRequest, http: Request) -> Summary:
    game = found(games.find_game(request.game_id))
    if len(request.records) != len(game.calls):
        raise HTTPException(422, "ต้องส่งผลครบทุกสาย")
    result = summary.build(game, request.records)
    count(http, *summary.tally(game, result))
    return result


@lru_cache
def fingerprint(path: str, changed: int, size: int) -> str:
    return f'"{sha256(Path(path).read_bytes()).hexdigest()[:32]}"'


class Pages(StaticFiles):
    """ดูว่าไฟล์เปลี่ยนไหมจากเนื้อไฟล์ ของเดิมดูขนาดกับวันที่ แต่บน Vercel ทุกไฟล์วันที่เดียวกัน แก้แล้วขนาดเท่าเดิมจะได้หน้าเก่า"""

    def file_response(self, full_path, stat_result, scope, status_code=200):
        etag = fingerprint(str(full_path), stat_result.st_mtime_ns, stat_result.st_size)
        asked = dict(scope["headers"]).get(b"if-none-match", b"").decode("latin-1")
        if etag in [tag.strip().removeprefix("W/") for tag in asked.split(",")]:
            return Response(status_code=304, headers={"etag": etag})
        return FileResponse(full_path, status_code=status_code, stat_result=stat_result, headers={"etag": etag})


app.mount("/", Pages(directory=Path(__file__).parent / "static", html=True))
