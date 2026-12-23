import asyncio
import base64
import collections
import json
import logging
import os
from dotenv import load_dotenv

load_dotenv()

from fastapi import FastAPI, UploadFile, File
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse, JSONResponse
from google import genai
from google.genai import types

from emitter import StatArbEmitter
from orchestrator import ttl_join_consumer

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
)

client: genai.Client | None = None   # created at startup, so importing needs no key

app = FastAPI(title="Arbiter", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)

signal_queue: asyncio.Queue = asyncio.Queue()
subscribers: set[asyncio.Queue] = set()   # one queue per connected SSE client
brief_history: collections.deque = collections.deque(maxlen=50)
_contract_cache: list[dict] = []


@app.on_event("startup")
async def startup():
    global _contract_cache, client
    api_key = os.environ.get("GOOGLE_API_KEY")
    if not api_key:
        raise RuntimeError("GOOGLE_API_KEY is not set. Copy .env.example to .env and add a Gemini key.")
    client = genai.Client(api_key=api_key)

    from polymarket import refresh_cache, get_contract_cache
    await refresh_cache()
    _contract_cache = get_contract_cache()

    emitter = StatArbEmitter(signal_queue)
    asyncio.create_task(emitter.run())

    async def on_brief_ready(brief: dict):
        brief_history.append(brief)
        for queue in subscribers:
            queue.put_nowait(brief)

    asyncio.create_task(
        ttl_join_consumer(signal_queue, client, on_brief_ready)
    )


@app.get("/briefs")
async def stream_briefs():
    async def event_generator():
        queue: asyncio.Queue = asyncio.Queue()
        # replay history first, then stream live briefs as they arrive
        for brief in brief_history:
            queue.put_nowait(brief)
        subscribers.add(queue)
        try:
            while True:
                brief = await queue.get()
                yield f"data: {json.dumps(brief, default=str)}\n\n"
        finally:
            subscribers.discard(queue)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.get("/presignals")
async def get_presignals():
    from presignal import scan_presignals
    results = scan_presignals(_contract_cache)
    return JSONResponse(content=results)


@app.post("/analyze-image")
async def analyze_image(file: UploadFile = File(...)):
    raw = await file.read()
    mime = file.content_type or "image/jpeg"

    prompt = """You are a macro analyst. Analyze this image — it may be a financial chart,
news headline, earnings slide, or economic data visualization.

Return ONLY valid JSON, no preamble, no markdown fences, matching this schema exactly:
{
  "sentiment": "<bullish | bearish | neutral>",
  "catalyst": "<identified macro event, theme, or data point — be specific>",
  "affected_sectors": ["<sector1>", "<sector2>"],
  "suggested_delta": <0.5 | 1.0 | 1.5>,
  "summary": "<one plain-english sentence a non-quant can understand>",
  "confidence": "<HIGH | MEDIUM | LOW>"
}

delta: 1.5=strongly confirms directional thesis, 1.0=related but oblique, 0.5=contradicts or noise"""

    try:
        response = client.models.generate_content(
            model="gemini-flash-latest",
            contents=[
                types.Part.from_bytes(data=raw, mime_type=mime),
                prompt,
            ]
        )
        raw_text = response.text.strip()
        if "```" in raw_text:
            parts = raw_text.split("```")
            raw_text = parts[1] if len(parts) > 1 else raw_text
            if raw_text.startswith("json"):
                raw_text = raw_text[4:]
        return JSONResponse(content=json.loads(raw_text.strip()))
    except Exception as e:
        return JSONResponse(
            status_code=500,
            content={"error": str(e), "summary": "image analysis failed"}
        )


@app.get("/health")
async def health():
    return {
        "status": "ok",
        "sse_clients": len(subscribers),
        "briefs_in_history": len(brief_history),
        "signal_queue_depth": signal_queue.qsize(),
    }
