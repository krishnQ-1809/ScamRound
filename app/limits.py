"""จำกัดจำนวนครั้งที่เรียก AI นับในหน่วยความจำ ถ้ามีหลายเครื่องแต่ละเครื่องนับแยกกัน"""

import time
from collections import defaultdict, deque
from collections.abc import Callable
from threading import Lock

DAY = 24 * 60 * 60


class Limiter:
    def __init__(self, per_ip: int, window: int, per_day: int, clock: Callable[[], float] = time.time):
        self.per_ip, self.window, self.per_day, self.clock = per_ip, window, per_day, clock
        self.recent: dict[str, deque[float]] = defaultdict(deque)
        self.day, self.used = 0, 0
        self.lock = Lock()

    def allow(self, ip: str) -> bool:
        with self.lock:
            now = self.clock()
            if self.day != now // DAY:  # วันใหม่ ลืม IP เก่าทั้งหมดด้วย
                self.day, self.used = now // DAY, 0
                self.recent.clear()
            times = self.recent[ip]
            while times and times[0] <= now - self.window:
                times.popleft()
            if len(times) >= self.per_ip or self.used >= self.per_day:
                return False
            times.append(now)
            self.used += 1
            return True
