import json
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from ease.api import create_server


class ApiIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = create_server("127.0.0.1", 0)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base_url = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=2)

    def _post_json(self, path, body):
        request = Request(
            f"{self.base_url}{path}", data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json"}, method="POST",
        )
        with urlopen(request, timeout=8) as response:
            return response.status, json.loads(response.read())

    def test_health_endpoint(self):
        with urlopen(f"{self.base_url}/api/health", timeout=3) as response:
            body = json.loads(response.read())
            self.assertEqual(response.status, 200)
            self.assertEqual(body["status"], "ok")
            self.assertIn("compare", body["capabilities"])

    def test_static_dashboard_is_served_with_security_headers(self):
        with urlopen(self.base_url, timeout=3) as response:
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
            urlopen(request, timeout=3)
        self.assertEqual(error.exception.code, 400)

    def test_invalid_json_returns_400(self):
        request = Request(
            f"{self.base_url}/api/simulate", data=b"{bad",
            headers={"Content-Type": "application/json"}, method="POST",
        )
        with self.assertRaises(HTTPError) as error:
            urlopen(request, timeout=3)
        self.assertEqual(error.exception.code, 400)

    def test_invalid_scenario_returns_400(self):
        request = Request(
            f"{self.base_url}/api/simulate",
            data=json.dumps({"population": -10}).encode(),
            headers={"Content-Type": "application/json"}, method="POST",
        )
        with self.assertRaises(HTTPError) as error:
            urlopen(request, timeout=3)
        self.assertEqual(error.exception.code, 400)

    def test_wrong_content_type_returns_415(self):
        request = Request(
            f"{self.base_url}/api/simulate", data=b"{}",
            headers={"Content-Type": "text/plain"}, method="POST",
        )
        with self.assertRaises(HTTPError) as error:
            urlopen(request, timeout=3)
        self.assertEqual(error.exception.code, 415)

    def test_oversized_request_returns_413(self):
        request = Request(
            f"{self.base_url}/api/simulate", data=b" " * (64 * 1024 + 1),
            headers={"Content-Type": "application/json"}, method="POST",
        )
        with self.assertRaises(HTTPError) as error:
            urlopen(request, timeout=3)
        self.assertEqual(error.exception.code, 413)

    def test_unknown_api_route_returns_404(self):
        with self.assertRaises(HTTPError) as error:
            urlopen(f"{self.base_url}/api/unknown", timeout=3)
        self.assertEqual(error.exception.code, 404)


if __name__ == "__main__":
    unittest.main()
