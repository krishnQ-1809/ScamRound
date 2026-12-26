"""คุยกับ Gemini ไฟล์นี้ไฟล์เดียวที่รู้จัก Google ถ้าเปลี่ยนเจ้าให้เขียนไฟล์แบบนี้ใหม่"""

import httpx
from pydantic import BaseModel

from app.models import Message
from app.officer import Generate, Spoken

URL = "https://generativelanguage.googleapis.com/v1beta/interactions"
MODEL = "gemini-3.5-flash-lite"
TIMEOUT = 8  # วินาที นานกว่านี้ใช้บทสำรองดีกว่าให้ผู้เล่นรอ


def step(kind: str, text: str) -> dict:
    return {"type": kind, "content": [{"type": "text", "text": text}]}


def make_generate(
    key: str | None,
    model: str = MODEL,
    client: httpx.Client | None = None,
    answer: type[BaseModel] = Spoken,
    thinking: str = "minimal",
) -> Generate | None:
    """คืนฟังก์ชันขอคำตอบ หรือ None ถ้ายังไม่มีคีย์ answer คือแบบฟอร์มของคำตอบ"""
    key = (key or "").strip()
    if not key:
        return None
    client = client or httpx.Client(timeout=TIMEOUT)

    def generate(brief: str, messages: list[Message]) -> str:
        history = [step("user_input", "(รับสาย) ฮัลโหล")]  # ให้ฝั่งผู้เล่นเริ่มก่อนเสมอ
        for message in messages:
            kind = "user_input" if message.role == "player" else "model_output"
            history.append(step(kind, message.text))
        response = client.post(
            URL,
            headers={"x-goog-api-key": key, "Api-Revision": "2026-05-20"},
            json={
                "model": model,
                "system_instruction": brief,
                "input": history,
                "response_format": {"type": "text", "mime_type": "application/json", "schema": answer.model_json_schema()},
                "store": False,  # ไม่ให้เก็บประวัติไว้ต่อรอบ
                "generation_config": {"thinking_level": thinking, "max_output_tokens": 600 if answer is Spoken else 8000},
            },
        )
        response.raise_for_status()
        result = response.json()
        if result["status"] != "completed":
            raise RuntimeError(result["status"])
        return "".join(
            part["text"]
            for item in result["steps"]
            if item["type"] == "model_output"
            for part in item["content"]
            if part["type"] == "text"
        )

    return generate
