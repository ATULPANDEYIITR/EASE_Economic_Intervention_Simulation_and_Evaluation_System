"""Dependency-free HTTP API and static web server for EASE."""

from __future__ import annotations

from functools import partial
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from .engine import compare_scenarios, sensitivity_analysis, simulate
from .models import Scenario, ScenarioError

LOGGER = logging.getLogger("ease.api")
MAX_REQUEST_BYTES = 64 * 1024
DEFAULT_WEB_ROOT = Path(__file__).resolve().parent.parent / "web"


class EASERequestHandler(BaseHTTPRequestHandler):
    """Serve the EASE browser app and bounded JSON analysis endpoints."""

    server_version = "EASE"
    sys_version = ""

    def __init__(self, *args: Any, web_root: Path = DEFAULT_WEB_ROOT, **kwargs: Any):
        self.web_root = web_root.resolve()
        super().__init__(*args, **kwargs)

    def _send_bytes(
        self, status: int, content: bytes, content_type: str,
        *, cache_control: str = "no-store",
    ) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", cache_control)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "strict-origin-when-cross-origin")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self'; style-src 'self'; "
            "img-src 'self' data:; connect-src 'self'; object-src 'none'; "
            "base-uri 'self'; frame-ancestors 'none'",
        )
        self.end_headers()
        if content:
            self.wfile.write(content)

    def _send_json(self, status: int, payload: dict[str, Any]) -> None:
        content = json.dumps(
            payload, allow_nan=False, separators=(",", ":")
        ).encode("utf-8")
        self._send_bytes(status, content, "application/json; charset=utf-8")

    def do_GET(self) -> None:
        request_path = urlsplit(self.path).path
        if request_path == "/api/health":
            self._send_json(200, {
                "status": "ok", "service": "EASE", "version": "2.0.0",
                "capabilities": ["simulate", "compare", "sensitivity"],
            })
            return
        if request_path.startswith("/api/"):
            self._send_json(404, {"error": "API endpoint not found."})
            return

        relative_path = (
            "index.html" if request_path in {"", "/"} else request_path.lstrip("/")
        )
        candidate = (self.web_root / relative_path).resolve()
        try:
            candidate.relative_to(self.web_root)
        except ValueError:
            self._send_json(404, {"error": "Resource not found."})
            return
        if not candidate.is_file():
            self._send_json(404, {"error": "Resource not found."})
            return

        import mimetypes
        content_type, _ = mimetypes.guess_type(candidate.name)
        try:
            content = candidate.read_bytes()
        except OSError:
            self._send_json(500, {"error": "Unable to read the requested resource."})
            return
        cache = "no-cache" if candidate.name == "index.html" else "public, max-age=3600"
        self._send_bytes(
            200, content,
            f"{content_type or 'application/octet-stream'}; charset=utf-8",
            cache_control=cache,
        )

    def do_POST(self) -> None:
        route = urlsplit(self.path).path
        supported_routes = {
            "/api/simulate", "/api/compare", "/api/sensitivity",
        }
        if route not in supported_routes:
            self._send_json(404, {"error": "API endpoint not found."})
            return
        content_type = self.headers.get("Content-Type", "")
        if content_type.split(";", 1)[0].strip().lower() != "application/json":
            self._send_json(415, {"error": "Content-Type must be application/json."})
            return
        try:
            content_length = int(self.headers.get("Content-Length", ""))
        except ValueError:
            self._send_json(400, {"error": "A valid Content-Length header is required."})
            return
        if content_length < 1:
            self._send_json(400, {"error": "Request body must not be empty."})
            return
        if content_length > MAX_REQUEST_BYTES:
            self._send_json(413, {"error": "Request body exceeds the 64 KiB limit."})
            return

        try:
            raw_body = self.rfile.read(content_length)
            payload = json.loads(raw_body.decode("utf-8"))
            if route == "/api/simulate":
                if isinstance(payload, dict) and "scenario" in payload:
                    if set(payload) != {"scenario"}:
                        raise ScenarioError("Only the scenario property is accepted.")
                    payload = payload["scenario"]
                result = simulate(Scenario.from_mapping(payload))
            elif route == "/api/compare":
                if not isinstance(payload, dict) or set(payload) != {"scenarios"}:
                    raise ScenarioError("Comparison request must contain only scenarios.")
                result = compare_scenarios(payload["scenarios"])
            else:
                if not isinstance(payload, dict) or set(payload) != {
                    "scenario", "parameter", "values"
                }:
                    raise ScenarioError(
                        "Sensitivity request must contain scenario, parameter, and values."
                    )
                result = sensitivity_analysis(
                    payload["scenario"], payload["parameter"], payload["values"]
                )
        except UnicodeDecodeError:
            self._send_json(400, {"error": "Request body must be UTF-8 JSON."})
            return
        except json.JSONDecodeError:
            self._send_json(400, {"error": "Request body contains invalid JSON."})
            return
        except ScenarioError as exc:
            self._send_json(400, {"error": str(exc)})
            return
        except (ValueError, TypeError) as exc:
            self._send_json(400, {"error": str(exc)})
            return
        except Exception:
            LOGGER.exception("Unexpected analysis API error")
            self._send_json(500, {"error": "The analysis could not be completed."})
            return
        self._send_json(200, result)

    def do_OPTIONS(self) -> None:
        self._send_bytes(204, b"", "text/plain; charset=utf-8")

    def log_message(self, fmt: str, *args: Any) -> None:
        LOGGER.info("%s - %s", self.address_string(), fmt % args)


def create_server(
    host: str = "127.0.0.1", port: int = 8000,
    web_root: Path = DEFAULT_WEB_ROOT,
) -> ThreadingHTTPServer:
    """Create an HTTP server; the caller controls its lifecycle."""
    handler = partial(EASERequestHandler, web_root=web_root)
    return ThreadingHTTPServer((host, port), handler)


def serve(host: str = "127.0.0.1", port: int = 8000) -> None:
    """Run the local EASE web application until interrupted."""
    server = create_server(host, port)
    print(f"EASE is available at http://{host}:{server.server_port}")
    print("Press Ctrl+C to stop the server.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping EASE...")
    finally:
        server.server_close()
