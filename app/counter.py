"""นับจำนวนคนเล่นและผลการเล่น เก็บแค่ยอดรวมใน Redis ไม่เก็บว่าใครเล่นหรือพิมพ์อะไร

players คือเครื่องที่เล่นครั้งแรก, started คือเกมที่เริ่ม, finished คือเกมที่เล่นถึงหน้าเฉลย
<รหัสบท>:right กับ :wrong คือทายคนโทรแบบนั้นถูกหรือผิด, leak:<ชื่อเลข> คือเกมที่เลขนั้นหลุด, leak:none คือไม่มีเลขหลุด
ไม่ได้ตั้งค่าฐานข้อมูลหรือฐานข้อมูลล่ม เกมเล่นต่อได้ แค่ไม่ได้นับ
"""

import logging
import os
from collections.abc import Callable

import httpx

log = logging.getLogger(__name__)
TIMEOUT = 1  # วินาที ผู้เล่นรออยู่ นับไม่ทันก็ปล่อย

Count = Callable[..., None]


def ignore(*names: str) -> None:
    """ใช้เมื่อไม่ได้ตั้งค่าฐานข้อมูล เช่นตอนเล่นบนเครื่องตัวเอง"""


def make_count(url: str | None, token: str | None, client: httpx.Client | None = None) -> Count:
    if not url or not token:
        return ignore
    client = client or httpx.Client(timeout=TIMEOUT)

    def count(*names: str) -> None:
        try:
            answer = client.post(
                f"{url.rstrip('/')}/pipeline",
                headers={"Authorization": f"Bearer {token}"},
                json=[["INCR", name] for name in names],
            )
            answer.raise_for_status()
            if any("error" in item for item in answer.json()):
                log.warning("นับไม่ได้: Redis ไม่รับคำสั่ง")
        except Exception as error:  # นับไม่ได้ต้องไม่ทำให้เกมพัง และ log ชื่อปัญหาอย่างเดียว ไม่ให้ที่อยู่หลุด
            log.warning("นับไม่ได้: %s", type(error).__name__)

    return count


count = make_count(os.environ.get("KV_REST_API_URL"), os.environ.get("KV_REST_API_TOKEN"))  # ชื่อที่ Vercel ตั้งให้
