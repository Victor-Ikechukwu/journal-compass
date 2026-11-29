"""Gemini provider for the AI Advisor (Google Generative Language REST API, function calling).

Uses the same tools and system prompt as the Claude advisor in chat.py. Speed comes from:
  * catalogue context pre-fetched locally (chat.with_context), so most answers need ONE model call;
  * a fast default model with low thinking;
  * skipping models that just returned "busy"/rate-limit errors for a few minutes.
Configure with GEMINI_API_KEY, and optionally GEMINI_MODEL / GEMINI_THINKING, in .env.
"""
from __future__ import annotations

import json
import os
import time
from typing import AsyncIterator

import httpx

from .catalog import Catalog
from .chat import MAX_STEPS, SYSTEM, TOOLS, _valid, run_tool, with_context

API = "https://generativelanguage.googleapis.com/v1beta/models"
DEFAULT_MODELS = "gemini-3.5-flash-lite,gemini-3.1-flash-lite,gemini-3.5-flash"
RETRYABLE = {404, 429, 500, 503, 504}
BUSY_SECONDS = 300
TIMEOUT = httpx.Timeout(connect=8, read=15, write=10, pool=5)  # read = max silence between streamed chunks
_SCHEMA_KEYS = {"type", "description", "enum", "items", "properties", "required", "minimum", "maximum"}

_busy_until: dict[str, float] = {}
_no_thinking_cfg: set[str] = set()   # models that reject thinkingConfig


def models() -> list[str]:
    """Models to try in order; the next one is used when one is busy, rate-limited or times out."""
    return [m.strip() for m in os.getenv("GEMINI_MODEL", DEFAULT_MODELS).split(",") if m.strip()]


def model() -> str:
    return models()[0]


def enabled() -> bool:
    return bool(os.getenv("GEMINI_API_KEY"))


def _schema(s: dict) -> dict:
    """Convert a JSON-Schema tool definition to Gemini's OpenAPI-subset schema."""
    out = {}
    for k, v in s.items():
        if k not in _SCHEMA_KEYS:
            continue
        if k == "type":
            out[k] = v.upper()
        elif k == "items":
            out[k] = _schema(v)
        elif k == "properties":
            out[k] = {p: _schema(ps) for p, ps in v.items()}
        else:
            out[k] = v
    return out


FUNCTIONS = [{"functionDeclarations": [
    {"name": t["name"], "description": t["description"], "parameters": _schema(t["input_schema"])} for t in TOOLS
]}]


def _err(status: int, body: str) -> str:
    try:
        msg = json.loads(body)["error"]["message"]
    except (ValueError, KeyError, TypeError):
        msg = body[:300]
    if status == 429:
        return "Gemini quota or rate limit reached. Wait a minute and retry, or check your quota in Google AI Studio."
    if status in (401, 403):
        return f"Gemini rejected the API key ({status}). Check GEMINI_API_KEY in .env. {msg}"
    return f"Gemini API error ({status}): {msg}"


def _candidates() -> list[str]:
    now = time.time()
    ms = models()
    ready = [m for m in ms if _busy_until.get(m, 0) <= now]
    return ready or ms  # if every model is marked busy, try them all anyway


class _Retry(Exception):
    pass


async def gemini_stream(history: list[dict], cat: Catalog, http: httpx.AsyncClient) -> AsyncIterator[dict]:
    msgs = await with_context(history, cat, http)
    if not msgs:
        yield {"type": "error", "text": "Empty message."}
        return
    contents = [{"role": "user" if m["role"] == "user" else "model", "parts": [{"text": m["content"]}]}
                for m in msgs]
    headers = {"x-goog-api-key": os.environ["GEMINI_API_KEY"], "Content-Type": "application/json"}
    thinking = os.getenv("GEMINI_THINKING", "low")
    candidates = _candidates()  # shrinks to the first model that answers; thought signatures are model-specific

    for _ in range(MAX_STEPS):
        parts, finish, last_err = [], None, "No Gemini model is configured."
        for i, m in enumerate(candidates):
            gen = {"maxOutputTokens": 2048}
            if thinking and m not in _no_thinking_cfg:
                gen["thinkingConfig"] = {"thinkingLevel": thinking}
            body = {"systemInstruction": {"parts": [{"text": SYSTEM}]}, "contents": contents,
                    "tools": FUNCTIONS, "generationConfig": gen}
            got_output = False
            try:
                for attempt in range(2):  # second attempt only if the model rejects the thinking level
                    async with http.stream("POST", f"{API}/{m}:streamGenerateContent", params={"alt": "sse"},
                                           headers=headers, json=body, timeout=TIMEOUT) as r:
                        if r.status_code == 400 and attempt == 0 and "generationConfig" in body \
                                and "hinking" in (raw := (await r.aread()).decode(errors="replace")):
                            _no_thinking_cfg.add(m)
                            body["generationConfig"].pop("thinkingConfig", None)
                            continue
                        if r.status_code != 200:
                            raw = (await r.aread()).decode(errors="replace")
                            last_err = _err(r.status_code, raw)
                            if r.status_code in RETRYABLE:
                                _busy_until[m] = time.time() + BUSY_SECONDS
                                raise _Retry
                            yield {"type": "error", "text": last_err}
                            return
                        async for line in r.aiter_lines():
                            if not line.startswith("data:"):
                                continue
                            chunk = json.loads(line[5:])
                            cand = (chunk.get("candidates") or [{}])[0]
                            finish = cand.get("finishReason") or finish
                            for p in (cand.get("content") or {}).get("parts", []):
                                got_output = True
                                parts.append(p)  # keep every part (incl. thought signatures) unchanged
                                if p.get("text") and not p.get("thought"):
                                    yield {"type": "text", "text": p["text"]}
                    break
                candidates = [m]
                break
            except _Retry:
                continue
            except (httpx.HTTPError, ValueError) as e:
                _busy_until[m] = time.time() + BUSY_SECONDS
                last_err = f"Could not reach Gemini ({m}): {e.__class__.__name__}"
                if got_output or i == len(candidates) - 1:
                    yield {"type": "error", "text": last_err}
                    return
        else:
            yield {"type": "error", "text": last_err}
            return

        if finish in ("SAFETY", "PROHIBITED_CONTENT", "BLOCKLIST", "RECITATION"):
            yield {"type": "text", "text": "\n\nGemini declined to answer this request."}
            break
        calls = [p["functionCall"] for p in parts if "functionCall" in p]
        if not calls:
            break
        contents.append({"role": "model", "parts": parts})
        responses = []
        for c in calls:
            name, args = c.get("name", ""), c.get("args") or {}
            yield {"type": "tool", "name": name, "input": args}
            if not _valid(name, args):
                result = {"error": f"Invalid arguments for {name}: {json.dumps(args)[:500]}"}
            else:
                try:
                    result = await run_tool(name, args, cat, http)
                except Exception as e:  # tool failures go back to the model
                    result = {"error": f"Tool error: {e}"}
            fr = {"name": name, "response": json.loads(json.dumps(result, default=str))}
            if c.get("id"):
                fr["id"] = c["id"]
            responses.append({"functionResponse": fr})
        contents.append({"role": "user", "parts": responses})
        yield {"type": "text", "text": "\n\n"}
    yield {"type": "done"}
