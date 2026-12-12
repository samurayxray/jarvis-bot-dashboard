"""Controlli del backend: python -m unittest -v."""

import base64
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import socket
import subprocess
import tempfile
import threading
import unittest
from unittest.mock import patch

import requests
import app as dashboard


class TestServer(BaseHTTPRequestHandler):
    def do_GET(self):
        status_code = {"/ok": 200, "/broken": 503, "/redirect": 302}.get(self.path, 404)
        self.send_response(status_code)
        if status_code == 302:
            self.send_header("Location", "http://169.254.169.254/latest/meta-data/")
        self.end_headers()

    def log_message(self, *_args):
        pass


class DashboardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.http_server = ThreadingHTTPServer(("127.0.0.1", 0), TestServer)
        cls.server_thread = threading.Thread(target=cls.http_server.serve_forever, daemon=True)
        cls.server_thread.start()
        cls.server_url = f"http://127.0.0.1:{cls.http_server.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.http_server.shutdown()
        cls.http_server.server_close()
        cls.server_thread.join()

    def setUp(self):
        dashboard.app.config.update(TESTING=True, DASHBOARD_PASSWORD="")
        self.test_client = dashboard.app.test_client()

    def test_page_and_static_files(self):
        for resource_path in ("/", "/static/script.js", "/static/style.css", "/static/favicon.svg"):
            with self.subTest(path=resource_path):
                response = self.test_client.get(resource_path)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.headers["Cache-Control"], "no-store")
                response.close()

    def test_metrics_and_optional_gpu(self):
        with patch.object(dashboard.shutil, "which", return_value=None):
            metrics_data = self.test_client.get("/api/metrics").get_json()
        self.assertTrue(metrics_data["hostname"])
        self.assertGreater(metrics_data["ram"]["total"], 0)
        self.assertGreater(metrics_data["disk"]["total"], 0)
        self.assertGreaterEqual(metrics_data["cpu_percent"], 0)
        self.assertLessEqual(metrics_data["cpu_percent"], 100)
        self.assertEqual(metrics_data["gpus"], [])

    def test_real_http_status_and_redirect_not_followed(self):
        response = self.test_client.post("/api/check", json={"urls": [self.server_url + endpoint_path for endpoint_path in ("/ok", "/broken", "/redirect")]})
        self.assertEqual(response.status_code, 200)
        check_results = response.get_json()["results"]
        self.assertEqual([check_result["http_status"] for check_result in check_results], [200, 503, 302])
        self.assertEqual([check_result["status"] for check_result in check_results], ["online", "error", "online"])

    def test_invalid_requests(self):
        for invalid_payload in (None, [], {}, {"urls": "bad"}, {"urls": [self.server_url] * 21}, {"urls": [42]}, {"urls": ["file:///etc/passwd"]}, {"urls": ["http://user:pass@localhost/"]}, {"urls": ["http://localhost:99999/"]}):
            with self.subTest(payload=invalid_payload):
                response = self.test_client.post("/api/check", data=json.dumps(invalid_payload), content_type="application/json")
                self.assertEqual(response.status_code, 400)
        self.assertEqual(self.test_client.post("/api/check", data="bad", content_type="text/plain").status_code, 415)
        self.assertEqual(self.test_client.post("/api/check", data="{", content_type="application/json").status_code, 400)
        self.assertEqual(self.test_client.post("/api/check", json={"urls": []}).get_json(), {"results": []})

    def test_block_cross_site_and_untrusted_host(self):
        response = self.test_client.post("/api/check", json={"urls": []}, headers={"Origin": "https://other.example"})
        self.assertEqual(response.status_code, 403)
        response = self.test_client.post("/api/check", json={"urls": []}, headers={"Sec-Fetch-Site": "cross-site"})
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.test_client.get("/", headers={"Host": "other.example"}).status_code, 400)

    def test_remote_access_requires_password(self):
        self.assertEqual(self.test_client.get("/", environ_overrides={"REMOTE_ADDR": "192.168.1.20"}).status_code, 403)
        dashboard.app.config["DASHBOARD_PASSWORD"] = "test-password"
        self.assertEqual(self.test_client.get("/").status_code, 401)
        invalid_credentials = base64.b64encode(b"admin:wrong").decode()
        self.assertEqual(self.test_client.get("/", headers={"Authorization": f"Basic {invalid_credentials}"}).status_code, 401)
        valid_credentials = base64.b64encode(b"admin:test-password").decode()
        self.assertEqual(self.test_client.get("/", headers={"Authorization": f"Basic {valid_credentials}"}).status_code, 200)

    def test_network_failures_and_metadata_block(self):
        with patch.object(dashboard.requests.Session, "get", side_effect=requests.exceptions.Timeout):
            self.assertIn("scaduto", dashboard.check_site(self.server_url)["message"])
        with patch.object(dashboard.requests.Session, "get", side_effect=requests.exceptions.SSLError):
            self.assertIn("Certificato", dashboard.check_site(self.server_url)["message"])
        with patch.object(dashboard.socket, "getaddrinfo", side_effect=socket.gaierror):
            self.assertEqual(dashboard.check_site(self.server_url)["status"], "error")
        with patch.object(dashboard.requests.Session, "get") as mock_http_get:
            self.assertIn("non consentita", dashboard.check_site("http://169.254.169.254/")["message"])
            mock_http_get.assert_not_called()

    def test_gpu_parse_and_timeout(self):
        with patch.object(dashboard.shutil, "which", return_value="nvidia-smi"):
            with patch.object(dashboard.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, "Test GPU, 12, 512, 4096\n")):
                self.assertEqual(dashboard.gpu_stats()[0]["percent"], 12)
            with patch.object(dashboard.subprocess, "run", side_effect=subprocess.TimeoutExpired("nvidia-smi", 2)):
                self.assertEqual(dashboard.gpu_stats(), [])

    def test_server_configuration_and_processes(self):
        mock_process = type("Process", (), {"info": {"pid": 999999, "name": "python3", "cmdline": ["python3", "/srv/jarvis/main.py"], "status": "running"}})()
        with tempfile.TemporaryDirectory() as temporary_directory:
            services_file = Path(temporary_directory) / "services.json"
            services_file.write_text(json.dumps({"services": [
                {"name": "Sito", "type": "http", "url": self.server_url + "/ok"},
                {"name": "Jarvis", "type": "process", "match": "main.py"},
                {"name": "Bot spento", "type": "process", "match": "missing.py"},
            ]}), encoding="utf-8")
            with patch.object(dashboard, "SERVICES_FILE", services_file), patch.object(dashboard.psutil, "process_iter", return_value=[mock_process]), patch.object(dashboard.psutil, "net_connections", return_value=[]):
                services_data = self.test_client.get("/api/services").get_json()
                self.assertEqual([service_result["status"] for service_result in services_data["services"]], ["online", "online", "error"])
                self.assertEqual(services_data["services"][1]["pids"], [999999])
                self.assertNotIn("cmdline", str(services_data))
                services_file.write_text("bad json", encoding="utf-8")
                services_data = self.test_client.get("/api/services").get_json()
                self.assertTrue(services_data["warnings"])
                self.assertEqual(services_data["services"], [])

    def test_port_permission_failure(self):
        with patch.object(dashboard.psutil, "net_connections", side_effect=dashboard.psutil.AccessDenied):
            services_data = self.test_client.get("/api/services").get_json()
        self.assertEqual(services_data["listeners"], [])
        self.assertTrue(services_data["warnings"])


if __name__ == "__main__":
    unittest.main()
