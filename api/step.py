"""Stateless Vercel adapter. Only authenticated, encrypted checkpoints cross requests."""
from contextlib import closing
from http.server import BaseHTTPRequestHandler
import hmac
import traceback
import base64
from threading import Lock
from time import monotonic
import json
import os
import re
import sqlite3
from uuid import uuid4
import zlib

from cryptography.fernet import Fernet, InvalidToken
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.store.memory import InMemoryStore
from langgraph.types import Command

import scout

MAX_BODY = 2_000_000
TTL = 7200
LIMIT = 20
NAMES = ("ADZUNA_APP_ID", "ADZUNA_APP_KEY", "GROQ_API_KEY", "GEMINI_API_KEY", "GEMINI_MODEL")
if os.environ.get("VERCEL") or os.environ.get("SCOUT_CHECKPOINT_KEY"):
    scout.ENV = {k: os.environ[k].strip() for k in NAMES if os.environ.get(k)}


# Best-effort quota protection per warm worker. Never log or store client IPs.
_windows = {}
_lock = Lock()


def allow(ip, fresh):
    now = int(monotonic() // 60)
    client = hash(ip)
    with _lock:
        if _windows.get("minute") != now:
            _windows.clear()
            _windows["minute"] = now
        limits = [("steps", 180), ((client, "steps"), 40)]
        if fresh:
            limits.extend([("starts", 20), ((client, "starts"), 5)])
        if any(_windows.get(k, 0) >= limit for k, limit in limits):
            return False
        for k, _ in limits:
            _windows[k] = _windows.get(k, 0) + 1
        return True


def checkpoint_cipher():
    dedicated = os.environ.get("SCOUT_CHECKPOINT_KEY", "").strip()
    if dedicated:
        return Fernet(dedicated)
    # Domain separation keeps the provider secret out of checkpoint data.
    digest = hmac.digest(scout.ENV["ADZUNA_APP_KEY"].encode(), b"scout/checkpoint/v1", "sha256")
    return Fernet(base64.urlsafe_b64encode(digest))


def seal(conn, key, cipher):
    # A database image belongs to one thread. Authenticate before decompressing or loading.
    content = key.encode() + b"\n" + zlib.compress(conn.serialize(), level=3)
    token = cipher.encrypt(content).decode()
    if len(token) > MAX_BODY - 16000:
        raise scout.ScoutError("This run is too large for the hosted demo. Try a smaller target.")
    return token


def restore(conn, key, token, cipher):
    name, packed = cipher.decrypt(token.encode(), ttl=TTL).split(b"\n", 1)
    if name != key.encode():
        raise ValueError
    conn.deserialize(zlib.decompress(packed))


def valid_preferences(obj):
    return (isinstance(obj, dict) and type(obj.get("days")) is int and 1 <= obj["days"] <= 90
            and type(obj.get("target")) is int and 1 <= obj["target"] <= LIMIT)


def step(data, cipher):
    # Each invocation runs to the next human pause or completed wave of work.
    fresh = "request" in data
    key = "web-" + uuid4().hex if fresh else data.get("id")
    if not isinstance(key, str) or not re.fullmatch(r"web-[a-f0-9]{32}", key):
        raise ValueError
    config = {"configurable": {"thread_id": key}, "recursion_limit": scout.MAX_STEPS}
    store = InMemoryStore()
    defaults = data.get("defaults", {})
    if isinstance(defaults, dict):
        for country in scout.CURRENCIES:
            if valid_preferences(defaults.get(country)):
                store.put(scout.PREFS, country, {k: defaults[country][k] for k in ("days","target")})
    with closing(sqlite3.connect(":memory:", check_same_thread=False)) as conn:
        if not fresh:
            token = data.get("checkpoint")
            if not isinstance(token, str):
                raise ValueError
            restore(conn, key, token, cipher)
        graph = scout.graph(SqliteSaver(conn), store)
        if fresh:
            request = data["request"]
            if not isinstance(request, str) or not 1 <= len(request.strip()) <= 1000:
                raise ValueError
            cmd = {"request": request.strip(), "review_plan": True}
        else:
            snapshot = graph.get_state(config)
            cmd = None
            if snapshot.interrupts:
                question = snapshot.interrupts[0].value
                answer = data.get("answer")
                if isinstance(question, str):
                    if not isinstance(answer, str) or not 1 <= len(answer.strip()) <= 1000:
                        raise ValueError
                    if len(snapshot.values.get("dialogue", [])) >= 4:
                        raise scout.ScoutError("Please start a new search with a specific role, city and country.")
                elif not valid_preferences(answer):
                    raise ValueError
                cmd = Command(resume=answer)
            elif not snapshot.next or data.get("stage") != "continue":
                raise ValueError
        # Break before slow network steps. LangGraph skips the same breakpoint on resume.
        graph.invoke(cmd, config, interrupt_before=["search", "read_batch", "render"])
        snap = graph.get_state(config)
        state = snap.values
        if not snap.next:
            brief = scout.Brief.model_validate(state["brief"])
            result = {"id":key, "stage":"complete", "brief":brief.model_dump(mode="json"),
                      "markdown":brief.markdown()}
            text = json.dumps(result)
            if any(scout.ENV.get(k) and scout.ENV[k] in text for k in NAMES[:4]):
                raise ValueError
            return result
        result = {"id":key, "checkpoint":seal(conn, key, cipher)}
        if snap.interrupts:
            question = snap.interrupts[0].value
            if isinstance(question, str):
                return {**result, "stage":"clarify", "question":question}
            return {**result, "stage":"review", "plan":question["plan"],
                    "country":question["country"], "memory_used":question.get("memory_used",False)}
        stage = {"search":"search", "read_batch":"extract", "render":"render"}[snap.next[0]]
        return {**result, "stage":stage, "count":len(state.get("postings",{})),
                "read":len(state.get("readings",{})), "searches":state.get("searches",[])}


class handler(BaseHTTPRequestHandler):
    def reply(self, body, code=200):
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type","application/json; charset=utf-8")
        self.send_header("Cache-Control","private, no-store")
        self.send_header("Content-Length",str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        if not (scout.ENV.get("ADZUNA_APP_KEY") and scout.ENV.get("ADZUNA_APP_ID")):
            return self.reply({"message":"Live search needs Adzuna credentials in Production."},503)
        if not (scout.ENV.get("GROQ_API_KEY") or scout.ENV.get("GEMINI_API_KEY")):
            return self.reply({"message":"Live search needs a model provider in Production."},503)
        try:
            cipher = checkpoint_cipher()
        except (ValueError, TypeError):
            return self.reply({"message":"The server checkpoint key is invalid. Remove or replace it in Production."},503)
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= MAX_BODY or self.headers.get_content_type() != "application/json":
                raise ValueError
            data = json.loads(self.rfile.read(size))
            if not isinstance(data,dict):
                raise ValueError
            ip = self.headers.get("x-vercel-forwarded-for") or self.headers.get("x-forwarded-for") or "local"
            if not allow(ip.split(",")[0].strip(), "request" in data):
                return self.reply({"message":"Too many searches. Please try again in a minute."},429)
            result = step(data, cipher)
        except InvalidToken:
            return self.reply({"message":"The pause expired or is invalid. Start a new search."},410)
        except (ValueError, TypeError):
            return self.reply({"message":"Check the request, titles and target, then try again."},400)
        except scout.ScoutError as exc:
            # ScoutError is restricted to safe, actionable messages.
            return self.reply({"message":str(exc)},503)
        except scout.APIError as exc:
            status = getattr(exc, "status_code", None)
            message = "Model provider quota reached. Retry in a minute." if status == 429 else "Model provider unavailable. Retry this step."
            return self.reply({"message":message},503)
        except Exception as exc:
            # Report a support reference without request text, URLs, credentials or stack paths.
            frames = traceback.extract_tb(exc.__traceback__)
            refs = [str(f.lineno) for f in frames if f.filename.endswith(("scout.py","step.py"))]
            kind = type(exc).__name__
            ref = "-".join([kind, *refs[-3:]])
            print("Hosted step failed", ref)
            return self.reply({"message":"Search interrupted. Retry this step. Reference " + ref},503)
        self.reply(result)
