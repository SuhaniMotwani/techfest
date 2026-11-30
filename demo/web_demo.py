"""Localhost-only standard-library HTTP backend for the Anticipatory Shopping Agent demo."""
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import sys
from typing import Any, Dict, Optional, Tuple, Type
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from demo.helpers import (  # noqa: E402
    MAX_BODY_BYTES,
    SessionManager,
    WEB_EXAMPLE_REQUESTS,
    WebDemoRunner,
    load_search_budget_numbers,
    load_summary_numbers,
    validate_max_wasted,
    validate_request_text,
)

INDEX_HTML_PATH = Path(__file__).resolve().parent / "static" / "index.html"
_RE_SESSION_WORD = re.compile(r"^/api/session/([a-fA-F0-9]{1,64})/word$")
_RE_SESSION_FINISH = re.compile(r"^/api/session/([a-fA-F0-9]{1,64})/finish$")


def _is_safe_path(raw_path: str) -> Tuple[bool, str]:
    """Reject path traversal / backslashes and allow only clean URL paths."""
    parsed = urlsplit(raw_path).path
    decoded = unquote(parsed)
    if ".." in parsed or ".." in decoded or "\\" in parsed or "\\" in decoded or "\x00" in decoded:
        return False, decoded
    return True, parsed


def make_handler(
    runner: WebDemoRunner,
    sessions: SessionManager,
    index_path: Path = INDEX_HTML_PATH,
) -> Type[BaseHTTPRequestHandler]:
    """Create a request handler bound to a WebDemoRunner and SessionManager."""

    class DemoHandler(BaseHTTPRequestHandler):
        server_version = "AgentXDemo/1.1"

        def log_message(self, format: str, *args: Any) -> None:
            return

        def _log_request(self, method: str, path: str, status: int, text_len: int = 0) -> None:
            safe_path = path.split("?")[0][:80]
            sys.stderr.write(f"{method} {safe_path} {status} text_len={text_len}\n")
            sys.stderr.flush()

        def _send_bytes(
            self,
            status: int,
            body: bytes,
            content_type: str,
            text_len: int = 0,
        ) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)
            self._log_request(self.command, self.path, status, text_len=text_len)

        def _send_json(self, status: int, payload: Dict[str, Any], text_len: int = 0) -> None:
            data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self._send_bytes(status, data, "application/json; charset=utf-8", text_len=text_len)

        def _read_json_body(self, allow_empty: bool = False) -> Tuple[Optional[Dict[str, Any]], Optional[Tuple[int, str]]]:
            raw_len = self.headers.get("Content-Length")
            if raw_len is None:
                if allow_empty:
                    return {}, None
                return None, (400, "Missing request body.")
            try:
                content_len = int(raw_len)
            except ValueError:
                return None, (400, "Invalid Content-Length header.")
            if content_len < 0:
                return None, (400, "Invalid Content-Length header.")
            if content_len > MAX_BODY_BYTES:
                _ = self.rfile.read(min(content_len, MAX_BODY_BYTES + 1))
                return None, (413, "Request body exceeds the 4 KB limit.")
            if content_len == 0:
                if allow_empty:
                    return {}, None
                return None, (400, "Missing request body.")
            raw_body = self.rfile.read(content_len)
            if len(raw_body) > MAX_BODY_BYTES:
                return None, (413, "Request body exceeds the 4 KB limit.")
            try:
                payload = json.loads(raw_body.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                return None, (400, "Invalid JSON body.")
            if not isinstance(payload, dict):
                return None, (400, "JSON body must be an object.")
            return payload, None

        def do_GET(self) -> None:
            try:
                ok, clean_path = _is_safe_path(self.path)
                if not ok:
                    self._send_json(400, {"error": "Invalid request path."})
                    return

                if clean_path == "/":
                    if not index_path.is_file():
                        self._send_json(404, {"error": "Demo page is missing."})
                        return
                    self._send_bytes(200, index_path.read_bytes(), "text/html; charset=utf-8")
                    return

                if clean_path == "/api/examples":
                    self._send_json(
                        200,
                        {
                            "examples": WEB_EXAMPLE_REQUESTS,
                            "default_max_wasted": runner.default_max_wasted,
                        },
                    )
                    return

                if clean_path == "/api/summary":
                    data = load_summary_numbers()
                    if data is None:
                        self._send_json(200, {"available": False})
                    else:
                        self._send_json(200, {"available": True, **data})
                    return

                if clean_path == "/api/budget":
                    data = load_search_budget_numbers()
                    if data is None:
                        self._send_json(200, {"available": False})
                    else:
                        self._send_json(200, {"available": True, **data})
                    return

                self._send_json(404, {"error": "Not found."})
            except Exception:
                self._send_json(500, {"error": "Unexpected server error."})

        def do_POST(self) -> None:
            text_len = 0
            try:
                ok, clean_path = _is_safe_path(self.path)
                if not ok:
                    self._send_json(400, {"error": "Invalid request path."})
                    return

                if clean_path == "/api/run":
                    payload, err = self._read_json_body(allow_empty=False)
                    if err is not None or payload is None:
                        self._send_json(err[0], {"error": err[1]})
                        return
                    if "text" not in payload:
                        self._send_json(400, {"error": "Send a JSON object with a 'text' field."})
                        return
                    raw_text = payload.get("text")
                    if isinstance(raw_text, str):
                        text_len = len(raw_text)
                    cleaned, err_msg, err_status = validate_request_text(raw_text)
                    if err_msg is not None or cleaned is None:
                        self._send_json(err_status, {"error": err_msg or "Invalid request."}, text_len=text_len)
                        return
                    max_wasted, mw_err = validate_max_wasted(payload.get("max_wasted"))
                    if mw_err is not None:
                        self._send_json(400, {"error": mw_err}, text_len=len(cleaned))
                        return
                    result = runner.run_request(cleaned, request_id="web-demo", max_wasted=max_wasted)
                    self._send_json(200, result, text_len=len(cleaned))
                    return

                if clean_path == "/api/session":
                    payload, err = self._read_json_body(allow_empty=True)
                    if err is not None or payload is None:
                        self._send_json(err[0], {"error": err[1]})
                        return
                    max_wasted, mw_err = validate_max_wasted(payload.get("max_wasted"))
                    if mw_err is not None:
                        self._send_json(400, {"error": mw_err})
                        return
                    data, serr, sstatus = sessions.create_session(max_wasted=max_wasted)
                    if serr is not None or data is None:
                        self._send_json(sstatus, {"error": serr or "Could not create session."})
                        return
                    self._send_json(200, data)
                    return

                m_word = _RE_SESSION_WORD.match(clean_path)
                if m_word:
                    payload, err = self._read_json_body(allow_empty=False)
                    if err is not None or payload is None:
                        self._send_json(err[0], {"error": err[1]})
                        return
                    raw_w = payload.get("word")
                    if isinstance(raw_w, str):
                        text_len = len(raw_w)
                    step_obj, werr, wstatus = sessions.feed_word(m_word.group(1), raw_w)
                    if werr is not None or step_obj is None:
                        self._send_json(wstatus, {"error": werr or "Invalid word."}, text_len=text_len)
                        return
                    self._send_json(200, step_obj, text_len=text_len)
                    return

                m_fin = _RE_SESSION_FINISH.match(clean_path)
                if m_fin:
                    fin_obj, ferr, fstatus = sessions.finish_session(m_fin.group(1))
                    if ferr is not None or fin_obj is None:
                        self._send_json(fstatus, {"error": ferr or "Session unavailable."})
                        return
                    self._send_json(200, fin_obj)
                    return

                if clean_path.startswith("/api/session/"):
                    self._send_json(404, {"error": "Session not found."})
                    return

                self._send_json(404, {"error": "Not found."})
            except Exception:
                self._send_json(500, {"error": "Could not run request cleanly."}, text_len=text_len)

    return DemoHandler


def create_server(
    host: str = "127.0.0.1",
    port: int = 8765,
    session_timeout_sec: float = 120.0,
    max_sessions: int = 4,
    max_session_words: int = 100,
) -> ThreadingHTTPServer:
    """Create the localhost-only demo HTTP server (port=0 picks an ephemeral port)."""
    runner = WebDemoRunner()
    sessions = SessionManager(
        max_sessions=max_sessions,
        idle_timeout_sec=session_timeout_sec,
        max_words=max_session_words,
    )
    handler = make_handler(runner, sessions)
    return ThreadingHTTPServer((host, port), handler)


def main() -> int:
    ap = argparse.ArgumentParser(description="Serve the offline Anticipatory Shopping Agent web demo.")
    ap.add_argument("--port", type=int, default=8765, help="Localhost port (default: 8765)")
    args = ap.parse_args()

    srv = create_server("127.0.0.1", args.port)
    actual_port = srv.server_address[1]
    url = f"http://127.0.0.1:{actual_port}/"
    print(f"Anticipatory Shopping Agent demo running at {url}", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down demo server.", flush=True)
    finally:
        srv.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
