"""Single-user dashboard. Bind only to loopback and serve an explicit allowlist."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import re
from threading import Lock, Thread
from urllib.parse import urlsplit
from uuid import uuid4

from langgraph.types import Command
from langgraph.checkpoint.sqlite import SqliteSaver

from scout import Brief, LOCAL, ROOT, ScoutError, graph, save_brief

PORT = 8765
HOSTS = {f"127.0.0.1:{PORT}", f"localhost:{PORT}"}
ASSETS = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
          "/style.css": ("style.css", "text/css")}
SAMPLES = {"dallas": "ambiguous", "bangalore": "clear"}
RUN_ID = re.compile(r"web-[a-f0-9]{32}")
lock = Lock()
runs = {}


def config(key):
    return {"configurable": {"thread_id": key}, "recursion_limit": 100}


def read_snapshot(key):
    with SqliteSaver.from_conn_string(str(LOCAL / "runs.sqlite")) as db:
        snapshot = graph(db).get_state(config(key))
    if not snapshot.values:
        raise ValueError("Unknown run")
    if snapshot.interrupts:
        value = snapshot.interrupts[0].value
        if isinstance(value, str):
            return {"stage": "clarify", "question": value}
        return {"stage": "review", "plan": value["plan"], "country": value["country"]}
    if snapshot.next:
        return {"stage": "error", "message": "The last step was interrupted. Retry this run."}
    brief = Brief.model_validate(snapshot.values["brief"])
    save_brief(key, brief)
    return {"stage": "complete", "brief": brief.model_dump(mode="json")}


def status(key):
    if key in SAMPLES:
        path = ROOT / "samples" / SAMPLES[key] / "brief.json"
        return {"stage": "complete", "brief": json.loads(path.read_text(encoding="utf-8"))}
    if not RUN_ID.fullmatch(key):
        raise ValueError("Unknown run")
    with lock:
        cached = runs.get(key)
    return cached or read_snapshot(key)


def update(key, value):
    with lock:
        runs[key] = value


def execute(key, command):
    try:
        with SqliteSaver.from_conn_string(str(LOCAL / "runs.sqlite")) as db:
            app = graph(db)
            for state in app.stream(command, config(key), stream_mode="values"):
                if not state or state.get("__interrupt__"):
                    continue
                searches = state.get("searches", [])
                count = len(state.get("postings", {}))
                details = {"searches": searches, "read": len(state.get("readings", {})), "count": count}
                if state.get("brief"):
                    stage = "render"
                elif count and details["read"] < count:
                    stage = "extract"
                elif state.get("plan"):
                    stage = "search"
                else:
                    stage = "intake"
                update(key, {"stage":stage, **details})
        update(key, read_snapshot(key))
    except ScoutError as exc:
        update(key, {"stage": "error", "message": str(exc)})
    except Exception as exc:
        update(key, {"stage": "error", "message": f"{type(exc).__name__}. Check provider access and retry."})


def run(data):
    if not isinstance(data, dict):
        raise ValueError("Invalid request")
    key = data.get("id")
    if not key:
        request = data.get("request")
        if not isinstance(request, str) or not 1 <= len(request.strip()) <= 1000:
            raise ValueError("Enter a hiring request up to 1,000 characters.")
        key = "web-" + uuid4().hex
        command = {"request": request.strip(), "review_plan": True}
        update(key, {"stage": "intake"})
    else:
        if not isinstance(key, str) or not RUN_ID.fullmatch(key):
            raise ValueError("Invalid run")
        current = status(key)
        stage = current["stage"]
        if stage != data.get("stage") or stage not in ("review", "clarify", "error"):
            raise ValueError("This run has moved on. Refresh to continue.")
        value = data.get("answer")
        if stage == "clarify" and (not isinstance(value, str) or not value.strip() or len(value)>1000):
            raise ValueError("Enter a more specific answer.")
        if stage == "review" and not isinstance(value, dict):
            raise ValueError("Review the search plan first.")
        command = None if stage == "error" else Command(resume=value)
        with lock:
            if runs.get(key, current) != current:
                raise ValueError("The run is already active.")
            runs[key] = {"stage": "search" if stage == "review" else "intake"}
    Thread(target=execute, args=(key, command), daemon=True).start()
    return key


class Handler(BaseHTTPRequestHandler):
    def send_data(self, body, kind="application/json", code=200):
        if not isinstance(body, bytes):
            body = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.headers.get("Host") not in HOSTS:
            return self.send_error(403)
        path = urlsplit(self.path).path
        if path in ASSETS:
            name, kind = ASSETS[path]
            return self.send_data((ROOT / "web" / name).read_bytes(), kind)
        if path.startswith("/download/"):
            try:
                _, _, key, ext = path.split("/")
                item = status(key)
                if item["stage"] != "complete" or ext not in {"json", "md"}:
                    raise ValueError
                brief = Brief.model_validate(item["brief"])
                if ext == "md":
                    return self.send_data(brief.markdown().encode(), "text/markdown")
                return self.send_data(brief.model_dump_json(indent=2).encode())
            except (ValueError, KeyError, OSError):
                return self.send_data({"message":"File unavailable."}, code=404)
        if path.startswith("/run/"):
            try:
                return self.send_data(status(path[5:]))
            except (ValueError, OSError, KeyError):
                return self.send_data({"message": "Run unavailable."}, code=404)
        self.send_error(404)

    def do_POST(self):
        host = self.headers.get("Host")
        if (host not in HOSTS or self.headers.get("Origin") != "http://" + host
                or self.path != "/run" or self.headers.get_content_type() != "application/json"):
            return self.send_error(403)
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 8192:
                raise ValueError
            key = run(json.loads(self.rfile.read(size)))
            self.send_data({"id": key}, code=202)
        except (ValueError, TypeError):
            self.send_data({"message": "Check the fields or refresh this run and try again."}, code=400)


if __name__ == "__main__":
    LOCAL.mkdir(exist_ok=True)
    with ThreadingHTTPServer(("127.0.0.1", PORT), Handler) as server:
        print(f"Talent Market Scout: http://127.0.0.1:{PORT}", flush=True)
        server.serve_forever()
