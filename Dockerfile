# ขั้นที่ 1 ลงไลบรารีตามรุ่นที่ล็อกไว้ใน uv.lock
FROM python:3.14-slim AS packages
COPY --from=ghcr.io/astral-sh/uv:0.13.5 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_PYTHON_DOWNLOADS=0
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev

# ขั้นที่ 2 image ที่ใช้จริง มีแค่ไลบรารีกับตัวเกม
FROM python:3.14-slim
WORKDIR /app
COPY --from=packages /app/.venv .venv
COPY app app
# ไม่รันเป็น root ถ้าเกมมีช่องโหว่ คนเจาะจะแก้ไฟล์ในเครื่องไม่ได้
USER 1000
EXPOSE 8000
# คีย์ Gemini ใส่ตอนรัน (docker run --env-file .env) ไม่เก็บใน image
CMD ["/app/.venv/bin/uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
