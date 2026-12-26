"""Dependency-free HTTP API and static web server for EASE."""

from __future__ import annotations

from functools import partial
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
from pathlib import Path
from threading import BoundedSemaphore
from typing import Any
from urllib.parse import urlsplit

from .engine import compare_scenarios, sensitivity_analysis, simulate
from .models import Scenario, ScenarioError

LOGGER = logging.getLogger("ease.api")
MAX_REQUEST_BYTES = 64 * 1024
MAX_WORKERS = 16
REQUEST_TIMEOUT_SECONDS = 10.0
DEFAULT_WEB_ROOT = Path(__file__).resolve().parent.parent / "web"


def _unique_json_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    """Build a JSON object while rejecting ambiguous duplicate properties."""
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate JSON property: {key}.")
        result[key] = value
    return result


def _reject_json_constant(value: str) -> None:
    """Reject JavaScript-style NaN and Infinity tokens, which are not JSON."""
    raise ValueError(f"Invalid JSON numeric constant: {value}.")


class BoundedThreadingHTTPServer(ThreadingHTTPServer):
    """Threaded server with a finite worker budget and bounded accept backlog."""

    request_queue_size = 32
    daemon_threads = True

    def __init__(self, server_address: tuple[str, int], handler_class: type, *, max_workers: int):
        if isinstance(max_workers, bool) or not isinstance(max_workers, int) or max_workers < 1:
            raise ValueError("max_workers must be a positive integer.")
        self._worker_slots = BoundedSemaphore(max_workers)
        super().__init__(server_address, handler_class)

    def process_request(self, request: Any, client_address: Any) -> None:
        if not self._worker_slots.acquire(blocking=False):
            body = b'{"error":"Server is busy. Try again shortly."}'
            response = (
                b"HTTP/1.1 503 Service Unavailable\r\n"
                b"Content-Type: application/json; charset=utf-8\r\n"
                b"Cache-Control: no-store\r\n"
                b"X-Content-Type-Options: nosniff\r\n"
                + f"Content-Length: {len(body)}\r\n".encode("ascii")
                + b"Retry-After: 1\r\n"
                + b"Connection: close\r\n\r\n"
                + body
            )
            try:
                request.settimeout(1.0)
                request.sendall(response)
            except OSError:
                pass
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except Exception:
            self._worker_slots.release()
            raise

    def process_request_thread(self, request: Any, client_address: Any) -> None:
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._worker_slots.release()


class EASERequestHandler(BaseHTTPRequestHandler):
    """Serve the EASE browser app and bounded JSON analysis endpoints."""

    server_version = "EASE"
    sys_version = ""

    def setup(self) -> None:
        super().setup()
        self.connection.settimeout(REQUEST_TIMEOUT_SECONDS)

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
        if self.headers.get("Transfer-Encoding") is not None:
            self._send_json(400, {"error": "Transfer-Encoding is not supported."})
            return
        content_lengths = self.headers.get_all("Content-Length", [])
        if (
            len(content_lengths) != 1
            or not content_lengths[0].isascii()
            or not content_lengths[0].isdecimal()
        ):
            self._send_json(400, {"error": "Exactly one valid Content-Length header is required."})
            return
        if len(content_lengths[0]) > len(str(MAX_REQUEST_BYTES)):
            self._send_json(413, {"error": "Request body exceeds the 64 KiB limit."})
            return
        content_length = int(content_lengths[0])
        if content_length < 1:
            self._send_json(400, {"error": "Request body must not be empty."})
            return
        if content_length > MAX_REQUEST_BYTES:
            self._send_json(413, {"error": "Request body exceeds the 64 KiB limit."})
            return

        try:
            raw_body = self.rfile.read(content_length)
            payload = json.loads(
                raw_body.decode("utf-8"),
                object_pairs_hook=_unique_json_object,
                parse_constant=_reject_json_constant,
            )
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
    web_root: Path = DEFAULT_WEB_ROOT, *, max_workers: int = MAX_WORKERS,
) -> ThreadingHTTPServer:
    """Create a bounded HTTP server; the caller controls its lifecycle."""
    handler = partial(EASERequestHandler, web_root=web_root)
    return BoundedThreadingHTTPServer((host, port), handler, max_workers=max_workers)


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
