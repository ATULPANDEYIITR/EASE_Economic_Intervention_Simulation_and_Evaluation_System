"""Dependency-free HTTP API and static web server for EASE."""

from __future__ import annotations

from functools import partial
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import hmac
import logging
import os
from pathlib import Path
import re
from threading import BoundedSemaphore
from typing import Any
from urllib.parse import parse_qs, urlsplit

from . import __version__
from .auth import AuthService, AuthenticationRateLimitError, AuthenticationError
from .engine import compare_scenarios, sensitivity_analysis, simulate
from .models import Scenario, ScenarioError
from .storage import ScenarioStore

LOGGER = logging.getLogger("ease.api")
MAX_REQUEST_BYTES = 64 * 1024
MAX_WORKERS = 16
REQUEST_TIMEOUT_SECONDS = 10.0
DEFAULT_WEB_ROOT = Path(__file__).resolve().parent.parent / "web"
DEFAULT_DATABASE_PATH = Path(os.environ.get("EASE_DB_PATH", "data/ease.sqlite3"))


class RequestBodyError(ValueError):
    """An invalid or unsafe HTTP request body with its HTTP response status."""

    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status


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

    def __init__(
        self, *args: Any, web_root: Path = DEFAULT_WEB_ROOT,
        scenario_store: ScenarioStore, auth_service: AuthService, **kwargs: Any,
    ):
        self.web_root = web_root.resolve()
        self.scenario_store = scenario_store
        self.auth_service = auth_service
        self._auth_context: dict[str, Any] | None = None
        super().__init__(*args, **kwargs)

    def _send_bytes(
        self, status: int, content: bytes, content_type: str,
        *, cache_control: str = "no-store",
        extra_headers: dict[str, str] | None = None,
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
        for name, value in (extra_headers or {}).items():
            self.send_header(name, value)
        self.end_headers()
        if content:
            self.wfile.write(content)

    def _send_json(
        self, status: int, payload: dict[str, Any],
        *, extra_headers: dict[str, str] | None = None,
    ) -> None:
        content = json.dumps(
            payload, allow_nan=False, separators=(",", ":")
        ).encode("utf-8")
        self._send_bytes(
            status, content, "application/json; charset=utf-8",
            extra_headers=extra_headers,
        )

    def _session_token(self) -> str | None:
        cookie = SimpleCookie()
        try:
            cookie.load(self.headers.get("Cookie", ""))
        except Exception:
            return None
        morsel = cookie.get("ease_session")
        return morsel.value if morsel is not None else None

    def _current_session(self) -> dict[str, Any] | None:
        if self._auth_context is None:
            self._auth_context = self.auth_service.get_session(self._session_token())
        return self._auth_context

    def _require_auth(
        self, *, roles: set[str] | None = None, csrf: bool = False,
    ) -> dict[str, Any] | None:
        context = self._current_session()
        if context is None:
            self._send_json(401, {"error": "Authentication is required."})
            return None
        user = context["user"]
        if roles is not None and user["role"] not in roles:
            self._send_json(403, {"error": "Your account does not have permission to perform this action."})
            return None
        if csrf:
            supplied = self.headers.get("X-CSRF-Token", "")
            expected = context["csrf_token"]
            if not supplied or not hmac.compare_digest(supplied, expected):
                self._send_json(403, {"error": "The CSRF token is missing or invalid. Refresh your session and retry."})
                return None
        return context

    @staticmethod
    def _cookie_header(token: str, *, clear: bool = False) -> str:
        parts = [
            f"ease_session={token}",
            "Path=/",
            "HttpOnly",
            "SameSite=Strict",
            "Max-Age=0" if clear else "Max-Age=43200",
        ]
        if os.environ.get("EASE_COOKIE_SECURE", "0").strip().lower() in {"1", "true", "yes"}:
            parts.append("Secure")
        return "; ".join(parts)

    def _handle_login(self) -> None:
        try:
            payload = self._read_json_body()
            if not isinstance(payload, dict) or set(payload) != {"username", "password"}:
                raise RequestBodyError(400, "Login requires only username and password.")
            user = self.auth_service.authenticate(
                payload["username"], payload["password"],
                client_key=str(self.client_address[0]),
            )
            if user is None:
                self._send_json(401, {"error": "Invalid username or password."})
                return
            token, csrf_token, expires_at = self.auth_service.create_session(user["id"])
        except RequestBodyError as exc:
            self._send_body_error(exc)
            return
        except AuthenticationRateLimitError as exc:
            self._send_json(
                429, {"error": str(exc)},
                extra_headers={"Retry-After": "60"},
            )
            return
        except (ValueError, TypeError) as exc:
            self._send_json(400, {"error": str(exc)})
            return
        self._auth_context = None
        self._send_json(
            200,
            {"user": user, "csrf_token": csrf_token, "expires_at": expires_at},
            extra_headers={"Set-Cookie": self._cookie_header(token)},
        )

    def _handle_logout(self) -> None:
        context = self._require_auth(csrf=True)
        if context is None:
            return
        self.auth_service.revoke_session(self._session_token())
        self._auth_context = None
        self._send_json(
            200, {"status": "signed_out"},
            extra_headers={"Set-Cookie": self._cookie_header("", clear=True)},
        )

    def _owner_scope(self) -> tuple[int, bool]:
        user = self._current_session()["user"]
        return user["id"], user["role"] == "admin"

    def do_GET(self) -> None:
        parsed_url = urlsplit(self.path)
        request_path = parsed_url.path
        if request_path == "/api/health":
            try:
                storage_status = self.scenario_store.health_check()
            except Exception:
                LOGGER.exception("EASE storage readiness check failed")
                self._send_json(503, {"status": "error", "service": "EASE", "error": "Storage is unavailable."})
                return
            self._send_json(200, {
                "status": "ok", "service": "EASE", "version": __version__,
                "storage": storage_status,
                "capabilities": ["simulate", "compare", "sensitivity", "scenarios", "authentication", "roles"],
            })
            return

        if request_path.startswith("/api/"):
            context = self._require_auth()
            if context is None:
                return
            if request_path == "/api/auth/me":
                self._send_json(200, {
                    "user": context["user"],
                    "csrf_token": context["csrf_token"],
                    "expires_at": context["expires_at"],
                })
                return
            if request_path == "/api/users":
                if self._require_auth(roles={"admin"}) is None:
                    return
                self._send_json(200, {"users": self.auth_service.list_users()})
                return
            if request_path == "/api/scenarios":
                user_id, include_all = self._owner_scope()
                try:
                    query = parse_qs(parsed_url.query, keep_blank_values=True, strict_parsing=False)
                    if set(query) - {"q", "limit", "offset"} or any(len(values) != 1 for values in query.values()):
                        raise ValueError("Use only one q, limit, and offset query parameter.")
                    limit = int(query.get("limit", ["25"])[0])
                    offset = int(query.get("offset", ["0"])[0])
                    result = self.scenario_store.list(
                        owner_user_id=user_id, include_all=include_all,
                        query=query.get("q", [""])[0], limit=limit, offset=offset,
                    )
                except (ValueError, TypeError) as exc:
                    self._send_json(400, {"error": str(exc)})
                    return
                self._send_json(200, result)
                return
            scenario_match = re.fullmatch(r"/api/scenarios/([1-9][0-9]{0,9})", request_path)
            if scenario_match:
                user_id, include_all = self._owner_scope()
                record = self.scenario_store.get(
                    int(scenario_match.group(1)), owner_user_id=user_id,
                    include_all=include_all,
                )
                if record is None:
                    self._send_json(404, {"error": "Saved scenario not found."})
                else:
                    self._send_json(200, {"scenario": record})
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
        cache = "no-cache" if candidate.suffix in {".html", ".js", ".css"} else "public, max-age=3600"
        self._send_bytes(
            200, content,
            f"{content_type or 'application/octet-stream'}; charset=utf-8",
            cache_control=cache,
        )

    def _read_json_body(self) -> Any:
        content_type = self.headers.get("Content-Type", "")
        if content_type.split(";", 1)[0].strip().lower() != "application/json":
            raise RequestBodyError(415, "Content-Type must be application/json.")
        if self.headers.get("Transfer-Encoding") is not None:
            raise RequestBodyError(400, "Transfer-Encoding is not supported.")
        content_lengths = self.headers.get_all("Content-Length", [])
        if (
            len(content_lengths) != 1
            or not content_lengths[0].isascii()
            or not content_lengths[0].isdecimal()
        ):
            raise RequestBodyError(400, "Exactly one valid Content-Length header is required.")
        if len(content_lengths[0]) > len(str(MAX_REQUEST_BYTES)):
            raise RequestBodyError(413, "Request body exceeds the 64 KiB limit.")
        content_length = int(content_lengths[0])
        if content_length < 1:
            raise RequestBodyError(400, "Request body must not be empty.")
        if content_length > MAX_REQUEST_BYTES:
            raise RequestBodyError(413, "Request body exceeds the 64 KiB limit.")

        raw_body = self.rfile.read(content_length)
        if len(raw_body) != content_length:
            raise RequestBodyError(400, "Request body ended before Content-Length bytes were received.")
        try:
            return json.loads(
                raw_body.decode("utf-8"),
                object_pairs_hook=_unique_json_object,
                parse_constant=_reject_json_constant,
            )
        except UnicodeDecodeError as exc:
            raise RequestBodyError(400, "Request body must be UTF-8 JSON.") from exc
        except json.JSONDecodeError as exc:
            raise RequestBodyError(400, "Request body contains invalid JSON.") from exc
        except ValueError as exc:
            raise RequestBodyError(400, str(exc)) from exc

    def _send_body_error(self, error: RequestBodyError) -> None:
        self._send_json(error.status, {"error": str(error)})

    def do_POST(self) -> None:
        route = urlsplit(self.path).path
        if route == "/api/auth/login":
            self._handle_login()
            return
        if route == "/api/auth/logout":
            self._handle_logout()
            return

        context = self._require_auth(csrf=True)
        if context is None:
            return
        user = context["user"]

        if route == "/api/users":
            if self._require_auth(roles={"admin"}, csrf=True) is None:
                return
            try:
                payload = self._read_json_body()
                if not isinstance(payload, dict) or set(payload) != {"username", "password", "role"}:
                    raise ValueError("User creation requires username, password, and role.")
                created = self.auth_service.create_user(
                    payload["username"], payload["password"], payload["role"],
                )
            except RequestBodyError as exc:
                self._send_body_error(exc)
                return
            except (ValueError, TypeError) as exc:
                self._send_json(400, {"error": str(exc)})
                return
            self._send_json(201, {"user": created})
            return

        supported_routes = {
            "/api/simulate", "/api/compare", "/api/sensitivity", "/api/scenarios",
        }
        if route not in supported_routes:
            self._send_json(404, {"error": "API endpoint not found."})
            return
        if route == "/api/scenarios" and user["role"] not in {"admin", "analyst"}:
            self._send_json(403, {"error": "Viewer accounts cannot save or modify policy scenarios."})
            return

        try:
            payload = self._read_json_body()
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
            elif route == "/api/sensitivity":
                if not isinstance(payload, dict) or set(payload) != {
                    "scenario", "parameter", "values"
                }:
                    raise ScenarioError(
                        "Sensitivity request must contain scenario, parameter, and values."
                    )
                result = sensitivity_analysis(
                    payload["scenario"], payload["parameter"], payload["values"]
                )
            else:
                if (
                    not isinstance(payload, dict)
                    or not {"name", "scenario"} <= set(payload)
                    or set(payload) - {"name", "notes", "scenario"}
                ):
                    raise ScenarioError(
                        "Saved scenario request must contain name, scenario, and optional notes."
                    )
                scenario = Scenario.from_mapping(payload["scenario"])
                record = self.scenario_store.create(
                    payload["name"], payload.get("notes", ""), scenario.to_dict(),
                    owner_user_id=user["id"],
                )
                self._send_json(201, {"scenario": record})
                return
        except RequestBodyError as exc:
            self._send_body_error(exc)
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

    def do_PUT(self) -> None:
        context = self._require_auth(csrf=True)
        if context is None:
            return
        request_path = urlsplit(self.path).path
        user = context["user"]

        user_match = re.fullmatch(r"/api/users/([1-9][0-9]{0,9})", request_path)
        if user_match:
            if self._require_auth(roles={"admin"}, csrf=True) is None:
                return
            try:
                payload = self._read_json_body()
                if (
                    not isinstance(payload, dict)
                    or not payload
                    or set(payload) - {"role", "is_active", "password"}
                ):
                    raise ValueError("User update accepts role, is_active, and/or password.")
                updated = self.auth_service.update_user(
                    int(user_match.group(1)),
                    role=payload.get("role"),
                    is_active=payload.get("is_active"),
                    password=payload.get("password"),
                )
            except RequestBodyError as exc:
                self._send_body_error(exc)
                return
            except (ValueError, TypeError) as exc:
                self._send_json(400, {"error": str(exc)})
                return
            if updated is None:
                self._send_json(404, {"error": "User not found."})
            elif (
                int(user_match.group(1)) == user["id"]
                and (
                    payload.get("role", user["role"]) != user["role"]
                    or payload.get("is_active") is False
                    or "password" in payload
                )
            ):
                self.auth_service.revoke_session(self._session_token())
                self._auth_context = None
                self._send_json(
                    200, {"user": updated, "reauthentication_required": True},
                    extra_headers={"Set-Cookie": self._cookie_header("", clear=True)},
                )
            else:
                self._send_json(200, {"user": updated})
            return

        match = re.fullmatch(r"/api/scenarios/([1-9][0-9]{0,9})", request_path)
        if not match:
            self._send_json(404, {"error": "API endpoint not found."})
            return
        if user["role"] not in {"admin", "analyst"}:
            self._send_json(403, {"error": "Viewer accounts cannot update policy scenarios."})
            return
        try:
            payload = self._read_json_body()
            if (
                not isinstance(payload, dict)
                or not {"name", "scenario"} <= set(payload)
                or set(payload) - {"name", "notes", "scenario"}
            ):
                raise ScenarioError(
                    "Saved scenario update must contain name, scenario, and optional notes."
                )
            scenario = Scenario.from_mapping(payload["scenario"])
            record = self.scenario_store.update(
                int(match.group(1)), payload["name"], payload.get("notes", ""),
                scenario.to_dict(), owner_user_id=user["id"],
                include_all=user["role"] == "admin",
            )
        except RequestBodyError as exc:
            self._send_body_error(exc)
            return
        except ScenarioError as exc:
            self._send_json(400, {"error": str(exc)})
            return
        except (ValueError, TypeError) as exc:
            self._send_json(400, {"error": str(exc)})
            return
        if record is None:
            self._send_json(404, {"error": "Saved scenario not found."})
        else:
            self._send_json(200, {"scenario": record})

    def do_DELETE(self) -> None:
        context = self._require_auth(csrf=True)
        if context is None:
            return
        user = context["user"]
        request_path = urlsplit(self.path).path
        match = re.fullmatch(r"/api/scenarios/([1-9][0-9]{0,9})", request_path)
        if not match:
            self._send_json(404, {"error": "API endpoint not found."})
            return
        if user["role"] not in {"admin", "analyst"}:
            self._send_json(403, {"error": "Viewer accounts cannot delete policy scenarios."})
            return
        if not self.scenario_store.delete(
            int(match.group(1)), owner_user_id=user["id"],
            include_all=user["role"] == "admin",
        ):
            self._send_json(404, {"error": "Saved scenario not found."})
            return
        self._send_bytes(204, b"", "application/json; charset=utf-8")

    def do_OPTIONS(self) -> None:
        self._send_bytes(204, b"", "text/plain; charset=utf-8")

    def log_message(self, fmt: str, *args: Any) -> None:
        LOGGER.info("%s - %s", self.address_string(), fmt % args)


def create_server(
    host: str = "127.0.0.1", port: int = 8000,
    web_root: Path = DEFAULT_WEB_ROOT, *, max_workers: int = MAX_WORKERS,
    database_path: str | Path | None = None,
) -> ThreadingHTTPServer:
    """Create a bounded HTTP server with a persistent scenario library."""
    if isinstance(max_workers, bool) or not isinstance(max_workers, int) or max_workers < 1:
        raise ValueError("max_workers must be a positive integer.")
    store = ScenarioStore(database_path or DEFAULT_DATABASE_PATH)
    auth_service = AuthService(store)
    handler = partial(
        EASERequestHandler, web_root=web_root, scenario_store=store,
        auth_service=auth_service,
    )
    return BoundedThreadingHTTPServer((host, port), handler, max_workers=max_workers)


def serve(host: str = "127.0.0.1", port: int = 8000) -> None:
    """Run the local EASE web application until interrupted."""
    logging.basicConfig(
        level=os.environ.get("EASE_LOG_LEVEL", "INFO").upper(),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    server = create_server(host, port)
    print(f"EASE is available at http://{host}:{server.server_port}")
    print("Press Ctrl+C to stop the server.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping EASE...")
    finally:
        server.server_close()
