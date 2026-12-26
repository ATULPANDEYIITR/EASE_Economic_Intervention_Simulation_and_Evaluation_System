import json
import socket
import threading
import tempfile
import time
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen as raw_urlopen

from ease.api import create_server
from ease.auth import AuthService
from ease.storage import ScenarioStore


class ApiIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary_directory = tempfile.TemporaryDirectory()
        database_path = Path(cls.temporary_directory.name) / "ease.sqlite3"
        cls.store = ScenarioStore(database_path)
        cls.auth = AuthService(cls.store)
        cls.admin = cls.auth.create_user("test-admin", "StrongTestAdmin#2026", "admin")
        cls.session_token, cls.csrf_token, _ = cls.auth.create_session(cls.admin["id"])
        cls.server = create_server("127.0.0.1", 0, database_path=database_path)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base_url = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=2)
        cls.temporary_directory.cleanup()

    def _open(self, request, timeout=3):
        if isinstance(request, str):
            request = Request(request)
        request.add_header("Cookie", f"ease_session={self.session_token}")
        if request.get_method() in {"POST", "PUT", "DELETE"} and not request.full_url.endswith("/api/auth/login"):
            request.add_header("X-CSRF-Token", self.csrf_token)
        return raw_urlopen(request, timeout=timeout)

    def _request_as(self, token, csrf_token, method, path, body=None):
        data = None if body is None else json.dumps(body).encode()
        headers = {"Cookie": f"ease_session={token}"}
        if method in {"POST", "PUT", "DELETE"}:
            headers["X-CSRF-Token"] = csrf_token
        if data is not None:
            headers["Content-Type"] = "application/json"
        request = Request(
            f"{self.base_url}{path}", data=data, headers=headers, method=method,
        )
        return raw_urlopen(request, timeout=5)

    def _request_json(self, method, path, body):
        request = Request(
            f"{self.base_url}{path}", data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json"}, method=method,
        )
        with self._open(request, timeout=8) as response:
            payload = json.loads(response.read()) if response.length != 0 else {}
            return response.status, payload

    def _post_json(self, path, body):
        return self._request_json("POST", path, body)

    def _put_json(self, path, body):
        return self._request_json("PUT", path, body)

    def test_health_endpoint(self):
        with self._open(f"{self.base_url}/api/health", timeout=3) as response:
            body = json.loads(response.read())
            self.assertEqual(response.status, 200)
            self.assertEqual(body["status"], "ok")
            self.assertIn("compare", body["capabilities"])
            self.assertIn("scenarios", body["capabilities"])
            self.assertIn("authentication", body["capabilities"])
            self.assertEqual(body["version"], "2.2.0")
            self.assertEqual(body["storage"]["status"], "ok")
            self.assertEqual(body["storage"]["schema_version"], 2)

    def test_static_dashboard_is_served_with_security_headers(self):
        with self._open(self.base_url, timeout=3) as response:
            content = response.read().decode("utf-8")
            self.assertEqual(response.status, 200)
            self.assertIn("EASE", content)
            self.assertEqual(response.headers["X-Content-Type-Options"], "nosniff")
            self.assertIn("frame-ancestors 'none'", response.headers["Content-Security-Policy"])

    def test_simulation_endpoint_returns_result(self):
        status, payload = self._post_json("/api/simulate", {"replications": 50})
        self.assertEqual(status, 200)
        self.assertEqual(payload["metadata"]["replications"], 50)

    def test_compare_endpoint_returns_pareto_frontier(self):
        base = {"replications": 50, "income_volatility": 0}
        status, payload = self._post_json("/api/compare", {"scenarios": [
            {"name": "Universal", "scenario": base},
            {"name": "Targeted", "scenario": {**base, "eligible_share": 0.4}},
        ]})
        self.assertEqual(status, 200)
        self.assertEqual(len(payload["results"]), 2)
        self.assertTrue(payload["pareto_frontier"])

    def test_sensitivity_endpoint_returns_sweep(self):
        status, payload = self._post_json("/api/sensitivity", {
            "scenario": {"replications": 50},
            "parameter": "transfer_per_household",
            "values": [10_000, 20_000, 30_000],
        })
        self.assertEqual(status, 200)
        self.assertEqual(len(payload["results"]), 3)

    def test_sensitivity_rejects_unknown_parameters(self):
        request = Request(
            f"{self.base_url}/api/sensitivity",
            data=json.dumps({
                "scenario": {"replications": 50},
                "parameter": "population",
                "values": [10, 20],
            }).encode(),
            headers={"Content-Type": "application/json"}, method="POST",
        )
        with self.assertRaises(HTTPError) as error:
            self._open(request, timeout=3)
        self.assertEqual(error.exception.code, 400)

    def test_invalid_json_returns_400(self):
        request = Request(
            f"{self.base_url}/api/simulate", data=b"{bad",
            headers={"Content-Type": "application/json"}, method="POST",
        )
        with self.assertRaises(HTTPError) as error:
            self._open(request, timeout=3)
        self.assertEqual(error.exception.code, 400)

    def test_invalid_scenario_returns_400(self):
        request = Request(
            f"{self.base_url}/api/simulate",
            data=json.dumps({"population": -10}).encode(),
            headers={"Content-Type": "application/json"}, method="POST",
        )
        with self.assertRaises(HTTPError) as error:
            self._open(request, timeout=3)
        self.assertEqual(error.exception.code, 400)

    def test_wrong_content_type_returns_415(self):
        request = Request(
            f"{self.base_url}/api/simulate", data=b"{}",
            headers={"Content-Type": "text/plain"}, method="POST",
        )
        with self.assertRaises(HTTPError) as error:
            self._open(request, timeout=3)
        self.assertEqual(error.exception.code, 415)

    def test_oversized_request_returns_413(self):
        request = Request(
            f"{self.base_url}/api/simulate", data=b" " * (64 * 1024 + 1),
            headers={"Content-Type": "application/json"}, method="POST",
        )
        with self.assertRaises(HTTPError) as error:
            self._open(request, timeout=3)
        self.assertEqual(error.exception.code, 413)

    def test_unknown_api_route_returns_404(self):
        with self.assertRaises(HTTPError) as error:
            self._open(f"{self.base_url}/api/unknown", timeout=3)
        self.assertEqual(error.exception.code, 404)


    def test_duplicate_json_object_properties_are_rejected(self):
        request = Request(
            f"{self.base_url}/api/simulate",
            data=b'{"replications":50,"replications":60}',
            headers={"Content-Type": "application/json"}, method="POST",
        )
        with self.assertRaises(HTTPError) as error:
            self._open(request, timeout=3)
        self.assertEqual(error.exception.code, 400)

    def test_nonstandard_json_numeric_constants_are_rejected(self):
        request = Request(
            f"{self.base_url}/api/simulate",
            data=b'{"mean_income":NaN}',
            headers={"Content-Type": "application/json"}, method="POST",
        )
        with self.assertRaises(HTTPError) as error:
            self._open(request, timeout=3)
        self.assertEqual(error.exception.code, 400)

    def test_server_returns_503_when_worker_limit_is_reached(self):
        server = create_server("127.0.0.1", 0, max_workers=1, database_path=Path(self.temporary_directory.name) / "saturation.sqlite3")
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        blocker = socket.create_connection(("127.0.0.1", server.server_port), timeout=2)
        try:
            # Leave the first request header incomplete so it holds the only worker.
            blocker.sendall(b"GET /api/health HTTP/1.1\r\nHost: localhost\r\n")
            time.sleep(0.6)
            with self.assertRaises(HTTPError) as error:
                self._open(f"http://127.0.0.1:{server.server_port}/api/health", timeout=3)
            self.assertEqual(error.exception.code, 503)
            self.assertIn("busy", error.exception.read().decode("utf-8"))
        finally:
            blocker.close()
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)


    def test_extremely_long_content_length_is_rejected(self):
        with socket.create_connection(("127.0.0.1", self.server.server_port), timeout=3) as client:
            request = (
                b"POST /api/simulate HTTP/1.0\r\n"
                b"Host: localhost\r\n"
                b"Content-Type: application/json\r\n"
                + f"Cookie: ease_session={self.session_token}\r\n".encode()
                + f"X-CSRF-Token: {self.csrf_token}\r\n".encode()
                + b"Content-Length: " + b"9" * 5000 + b"\r\n\r\n"
            )
            client.sendall(request)
            response = client.recv(4096)
        self.assertTrue(response.startswith(b"HTTP/1.0 413"))


    def test_scenario_library_create_list_read_update_and_delete(self):
        status, created = self._post_json("/api/scenarios", {
            "name": "Universal cash transfer",
            "notes": "Base case for appraisal",
            "scenario": {"replications": 50, "seed": 12},
        })
        self.assertEqual(status, 201)
        record = created["scenario"]
        self.assertEqual(record["name"], "Universal cash transfer")
        self.assertEqual(record["scenario"]["replications"], 50)

        with self._open(f"{self.base_url}/api/scenarios?q=Universal&limit=10", timeout=3) as response:
            listing = json.loads(response.read())
        self.assertEqual(listing["total"], 1)
        self.assertEqual(listing["items"][0]["id"], record["id"])

        with self._open(f"{self.base_url}/api/scenarios/{record['id']}", timeout=3) as response:
            detail = json.loads(response.read())["scenario"]
        self.assertEqual(detail["notes"], "Base case for appraisal")

        status, updated = self._put_json(f"/api/scenarios/{record['id']}", {
            "name": "Universal transfer - reviewed",
            "notes": "Updated notes",
            "scenario": {"replications": 100, "seed": 13},
        })
        self.assertEqual(status, 200)
        self.assertEqual(updated["scenario"]["name"], "Universal transfer - reviewed")
        self.assertEqual(updated["scenario"]["scenario"]["seed"], 13)

        request = Request(
            f"{self.base_url}/api/scenarios/{record['id']}", method="DELETE",
        )
        with self._open(request, timeout=3) as response:
            self.assertEqual(response.status, 204)
        with self.assertRaises(HTTPError) as error:
            self._open(f"{self.base_url}/api/scenarios/{record['id']}", timeout=3)
        self.assertEqual(error.exception.code, 404)

    def test_scenario_library_rejects_invalid_records_and_queries(self):
        for payload in (
            {"name": "", "scenario": {"replications": 50}},
            {"name": "Missing scenario"},
            {"name": "Bad scenario", "scenario": {"unknown": 1}},
        ):
            with self.subTest(payload=payload):
                request = Request(
                    f"{self.base_url}/api/scenarios", data=json.dumps(payload).encode(),
                    headers={"Content-Type": "application/json"}, method="POST",
                )
                with self.assertRaises(HTTPError) as error:
                    self._open(request, timeout=3)
                self.assertEqual(error.exception.code, 400)

        with self.assertRaises(HTTPError) as error:
            self._open(f"{self.base_url}/api/scenarios?limit=500", timeout=3)
        self.assertEqual(error.exception.code, 400)
        with self.assertRaises(HTTPError) as error:
            self._open(f"{self.base_url}/api/scenarios?limit=10&limit=20", timeout=3)
        self.assertEqual(error.exception.code, 400)


    def test_api_requires_an_authenticated_session(self):
        with self.assertRaises(HTTPError) as error:
            raw_urlopen(f"{self.base_url}/api/scenarios", timeout=3)
        self.assertEqual(error.exception.code, 401)

        request = Request(
            f"{self.base_url}/api/simulate",
            data=json.dumps({"replications": 50}).encode(),
            headers={"Content-Type": "application/json"}, method="POST",
        )
        with self.assertRaises(HTTPError) as error:
            raw_urlopen(request, timeout=3)
        self.assertEqual(error.exception.code, 401)

    def test_login_issues_httponly_strict_cookie_and_csrf_token(self):
        request = Request(
            f"{self.base_url}/api/auth/login",
            data=json.dumps({
                "username": "TEST-ADMIN", "password": "StrongTestAdmin#2026",
            }).encode(),
            headers={"Content-Type": "application/json"}, method="POST",
        )
        with raw_urlopen(request, timeout=3) as response:
            body = json.loads(response.read())
            cookie = response.headers["Set-Cookie"]
        self.assertEqual(body["user"]["role"], "admin")
        self.assertTrue(body["csrf_token"])
        self.assertIn("HttpOnly", cookie)
        self.assertIn("SameSite=Strict", cookie)
        self.assertIn("Max-Age=43200", cookie)

    def test_invalid_credentials_do_not_reveal_account_state(self):
        request = Request(
            f"{self.base_url}/api/auth/login",
            data=json.dumps({"username": "not-a-user", "password": "BadPassword#2026"}).encode(),
            headers={"Content-Type": "application/json"}, method="POST",
        )
        with self.assertRaises(HTTPError) as error:
            raw_urlopen(request, timeout=3)
        self.assertEqual(error.exception.code, 401)
        self.assertEqual(
            json.loads(error.exception.read())["error"],
            "Invalid username or password.",
        )

    def test_state_changing_requests_require_csrf_token(self):
        request = Request(
            f"{self.base_url}/api/simulate",
            data=json.dumps({"replications": 50}).encode(),
            headers={
                "Content-Type": "application/json",
                "Cookie": f"ease_session={self.session_token}",
            }, method="POST",
        )
        with self.assertRaises(HTTPError) as error:
            raw_urlopen(request, timeout=3)
        self.assertEqual(error.exception.code, 403)

    def test_session_logout_revokes_the_session(self):
        token, csrf, _ = self.auth.create_session(self.admin["id"])
        with self._request_as(token, csrf, "POST", "/api/auth/logout") as response:
            self.assertEqual(response.status, 200)
            self.assertIn("Max-Age=0", response.headers["Set-Cookie"])
        request = Request(
            f"{self.base_url}/api/auth/me",
            headers={"Cookie": f"ease_session={token}"},
        )
        with self.assertRaises(HTTPError) as error:
            raw_urlopen(request, timeout=3)
        self.assertEqual(error.exception.code, 401)

    def test_scenario_access_isolated_by_owner_and_viewers_are_read_only(self):
        analyst_a = self.auth.create_user("analyst-a", "AnalystA#Password2026", "analyst")
        analyst_b = self.auth.create_user("analyst-b", "AnalystB#Password2026", "analyst")
        viewer = self.auth.create_user("viewer-a", "ViewerA#Password2026", "viewer")
        token_a, csrf_a, _ = self.auth.create_session(analyst_a["id"])
        token_b, csrf_b, _ = self.auth.create_session(analyst_b["id"])
        viewer_token, viewer_csrf, _ = self.auth.create_session(viewer["id"])

        with self._request_as(token_a, csrf_a, "POST", "/api/scenarios", {
            "name": "Analyst A private policy",
            "scenario": {"replications": 50},
        }) as response:
            created = json.loads(response.read())["scenario"]
            self.assertEqual(response.status, 201)
        scenario_id = created["id"]

        with self._request_as(token_a, csrf_a, "GET", "/api/scenarios") as response:
            self.assertEqual(json.loads(response.read())["total"], 1)
        with self._request_as(token_b, csrf_b, "GET", "/api/scenarios") as response:
            self.assertEqual(json.loads(response.read())["total"], 0)
        with self.assertRaises(HTTPError) as error:
            self._request_as(token_b, csrf_b, "GET", f"/api/scenarios/{scenario_id}")
        self.assertEqual(error.exception.code, 404)
        with self.assertRaises(HTTPError) as error:
            self._request_as(token_b, csrf_b, "DELETE", f"/api/scenarios/{scenario_id}")
        self.assertEqual(error.exception.code, 404)
        with self.assertRaises(HTTPError) as error:
            self._request_as(token_b, csrf_b, "PUT", f"/api/scenarios/{scenario_id}", {
                "name": "Attempted takeover", "scenario": {"replications": 50},
            })
        self.assertEqual(error.exception.code, 404)

        with self._request_as(self.session_token, self.csrf_token, "GET", f"/api/scenarios/{scenario_id}") as response:
            self.assertEqual(json.loads(response.read())["scenario"]["name"], "Analyst A private policy")

        with self._request_as(viewer_token, viewer_csrf, "GET", "/api/scenarios") as response:
            self.assertEqual(json.loads(response.read())["total"], 0)
        with self.assertRaises(HTTPError) as error:
            self._request_as(viewer_token, viewer_csrf, "POST", "/api/scenarios", {
                "name": "Viewer write attempt", "scenario": {"replications": 50},
            })
        self.assertEqual(error.exception.code, 403)
        with self.assertRaises(HTTPError) as error:
            self._request_as(viewer_token, viewer_csrf, "PUT", f"/api/scenarios/{scenario_id}", {
                "name": "Viewer attempted update", "scenario": {"replications": 50},
            })
        self.assertEqual(error.exception.code, 403)
        with self.assertRaises(HTTPError) as error:
            self._request_as(viewer_token, viewer_csrf, "DELETE", f"/api/scenarios/{scenario_id}")
        self.assertEqual(error.exception.code, 403)
        with self._request_as(viewer_token, viewer_csrf, "POST", "/api/simulate", {
            "replications": 50,
        }) as response:
            self.assertEqual(response.status, 200)

    def test_admin_can_manage_accounts_and_deactivation_revokes_sessions(self):
        status, created = self._request_json("POST", "/api/users", {
            "username": "new-analyst",
            "password": "NewAnalyst#Password2026",
            "role": "analyst",
        })
        self.assertEqual(status, 201)
        user = created["user"]
        token, csrf, _ = self.auth.create_session(user["id"])
        status, updated = self._put_json(f"/api/users/{user['id']}", {"is_active": False})
        self.assertEqual(status, 200)
        self.assertFalse(updated["user"]["is_active"])

        request = Request(
            f"{self.base_url}/api/auth/me",
            headers={"Cookie": f"ease_session={token}"},
        )
        with self.assertRaises(HTTPError) as error:
            raw_urlopen(request, timeout=3)
        self.assertEqual(error.exception.code, 401)


    def test_admin_self_role_change_revokes_session_and_clears_cookie(self):
        secondary_admin = self.auth.create_user(
            "secondary-admin", "SecondaryAdmin#Password2026", "admin",
        )
        token, csrf, _ = self.auth.create_session(secondary_admin["id"])
        request = Request(
            f"{self.base_url}/api/users/{secondary_admin['id']}",
            data=json.dumps({"role": "analyst"}).encode(),
            headers={
                "Cookie": f"ease_session={token}",
                "X-CSRF-Token": csrf,
                "Content-Type": "application/json",
            },
            method="PUT",
        )
        with raw_urlopen(request, timeout=3) as response:
            body = json.loads(response.read())
            self.assertTrue(body["reauthentication_required"])
            self.assertIn("Max-Age=0", response.headers["Set-Cookie"])
        with self.assertRaises(HTTPError) as error:
            raw_urlopen(Request(
                f"{self.base_url}/api/auth/me",
                headers={"Cookie": f"ease_session={token}"},
            ), timeout=3)
        self.assertEqual(error.exception.code, 401)

    def test_non_admin_cannot_access_user_management(self):
        analyst = self.auth.create_user("regular-analyst", "RegularAnalyst#2026", "analyst")
        token, csrf, _ = self.auth.create_session(analyst["id"])
        with self.assertRaises(HTTPError) as error:
            self._request_as(token, csrf, "GET", "/api/users")
        self.assertEqual(error.exception.code, 403)

    def test_server_rejects_invalid_worker_limit(self):
        with self.assertRaises(ValueError):
            create_server("127.0.0.1", 0, max_workers=0)

if __name__ == "__main__":
    unittest.main()
