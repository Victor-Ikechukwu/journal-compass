"""Journal Compass - FastAPI entry point.

    .venv\\Scripts\\python -m uvicorn app.main:app --reload --port 8000
"""
from __future__ import annotations

import json
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")

import os  # noqa: E402

from . import chat, gemini, live, predatory  # noqa: E402


def provider() -> str | None:
    """'claude', 'gemini' or None (offline). AI_PROVIDER in .env forces a choice."""
    forced = os.getenv("AI_PROVIDER", "").lower()
    if forced == "claude" and chat.ai_enabled():
        return "claude"
    if forced == "gemini" and gemini.enabled():
        return "gemini"
    if chat.ai_enabled():
        return "claude"
    if gemini.enabled():
        return "gemini"
    return None
from .catalog import FIELDS, MODELS, Catalog  # noqa: E402

state: dict = {}


@asynccontextmanager
async def lifespan(_app: FastAPI):
    state["cat"] = Catalog()
    state["http"] = httpx.AsyncClient(follow_redirects=True)
    yield
    await state["http"].aclose()


app = FastAPI(title="Journal Compass", version="1.0", lifespan=lifespan)


def _list(v: str | None) -> list[str] | None:
    return [x for x in (v or "").split(",") if x] or None


@app.get("/api/meta")
def meta():
    cat: Catalog = state["cat"]
    p = provider()
    return {"fields": FIELDS, "models": MODELS, "stats": cat.stats(), "sources": cat.sources,
            "ai_enabled": p is not None, "provider": p,
            "model": {"claude": chat.MODEL, "gemini": gemini.model()}.get(p)}


@app.get("/api/journals")
def journals(q: str = "", fields: str | None = None, quartiles: str | None = None,
             indexes: str | None = None, models: str | None = None, free_only: bool = False,
             sort: str = "score", order: str | None = None, limit: int = Query(30, le=200), offset: int = 0,
             oa_only: bool = False, diamond_only: bool = False, wos_only: bool = False,
             types: str | None = None, min_metric: str | None = None, min_value: float = 0,
             max_pub_days: int | None = None, max_review_days: int | None = None):
    total, items = state["cat"].search(q=q, fields=_list(fields), quartiles=_list(quartiles),
                                       indexes=_list(indexes), models=_list(models),
                                       free_only=free_only, sort=sort, order=order, limit=limit, offset=offset,
                                       oa_only=oa_only, diamond_only=diamond_only, wos_only=wos_only,
                                       types=_list(types), min_metric=min_metric, min_value=min_value,
                                       max_pub_days=max_pub_days, max_review_days=max_review_days)
    return {"total": total, "items": items}


@app.get("/api/journals/{key}")
def journal(key: str):
    cat: Catalog = state["cat"]
    j = cat.get(key)
    if not j:
        raise HTTPException(404, "Journal not in catalogue")
    return cat.public(j)


class RecommendIn(BaseModel):
    text: str = Field(min_length=10, max_length=20000)
    fields: list[str] | None = None
    free_only: bool = True
    quartiles: list[str] | None = ["Q1", "Q2"]
    limit: int = 12


@app.post("/api/recommend")
def recommend(body: RecommendIn):
    return {"items": state["cat"].recommend(body.text, fields=body.fields, free_only=body.free_only,
                                            quartiles=body.quartiles, limit=min(body.limit, 30))}


class CheckIn(BaseModel):
    name: str = ""
    issn: str = ""
    url: str = ""
    text: str = Field("", max_length=20000)


@app.post("/api/check")
async def check(body: CheckIn):
    if not any([body.name, body.issn, body.url, body.text]):
        raise HTTPException(400, "Provide a journal name, ISSN, URL or invitation text.")
    return await predatory.assess(state["cat"], state["http"], body.name.strip(), body.issn.strip(),
                                  body.url.strip(), body.text)


@app.get("/api/live")
async def live_search(q: str = Query(min_length=2)):
    http = state["http"]
    if live.norm_issn(q):
        return await live.lookup(http, [q])
    return {"openalex_results": await live.openalex_search(http, q)}


class ChatIn(BaseModel):
    messages: list[dict] = Field(max_length=40)


@app.post("/api/chat")
async def chat_endpoint(body: ChatIn):
    cat, http = state["cat"], state["http"]

    p = provider()

    async def gen():
        if p:
            stream = chat.claude_stream if p == "claude" else gemini.gemini_stream
            async for ev in stream(body.messages, cat, http):
                yield f"data: {json.dumps(ev, default=str)}\n\n"
        else:
            text = await chat.offline_reply(body.messages, cat, http)
            yield f"data: {json.dumps({'type': 'text', 'text': text})}\n\n"
            yield f"data: {json.dumps({'type': 'done'})}\n\n"

    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


STATIC = ROOT / "static"
app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/sw.js")
def service_worker():
    return FileResponse(STATIC / "sw.js", media_type="application/javascript")


@app.get("/manifest.webmanifest")
def manifest():
    return FileResponse(STATIC / "manifest.webmanifest", media_type="application/manifest+json")


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")
