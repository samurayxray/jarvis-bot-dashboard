"""Controlli del backend: python -m unittest dont_touch.test_app -v."""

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
from dont_touch import app as dashboard


class ServerDiProva(BaseHTTPRequestHandler):
    def do_GET(self):
        che_numero_mi_dai = {"/ok": 200, "/broken": 503, "/redirect": 302}.get(self.path, 404)
        self.send_response(che_numero_mi_dai)
        if che_numero_mi_dai == 302:
            self.send_header("Location", "http://169.254.169.254/latest/meta-data/")
        self.end_headers()

    def log_message(self, *_argomenti):
        pass


class TestDashboard(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server_finto_ma_funzionante = ThreadingHTTPServer(("127.0.0.1", 0), ServerDiProva)
        cls.criceto_del_server = threading.Thread(target=cls.server_finto_ma_funzionante.serve_forever, daemon=True)
        cls.criceto_del_server.start()
        cls.casa_del_server_finto = f"http://127.0.0.1:{cls.server_finto_ma_funzionante.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.server_finto_ma_funzionante.shutdown()
        cls.server_finto_ma_funzionante.server_close()
        cls.criceto_del_server.join()

    def setUp(self):
        dashboard.app.config.update(TESTING=True, DASHBOARD_PASSWORD="")
        self.cliente_che_rompe_le_scatole = dashboard.app.test_client()

    def test_pagina_e_file_statici(self):
        for dove_sta_questa_roba in ("/", "/static/script.js", "/static/style.css", "/static/favicon.svg"):
            with self.subTest(path=dove_sta_questa_roba):
                risposta = self.cliente_che_rompe_le_scatole.get(dove_sta_questa_roba)
                self.assertEqual(risposta.status_code, 200)
                self.assertEqual(risposta.headers["Cache-Control"], "no-store")
                risposta.close()

    def test_risorse_e_gpu_opzionale(self):
        with patch.object(dashboard.shutil, "which", return_value=None):
            quanto_suda_il_server = self.cliente_che_rompe_le_scatole.get("/api/metrics").get_json()
        self.assertTrue(quanto_suda_il_server["hostname"])
        self.assertGreater(quanto_suda_il_server["ram"]["total"], 0)
        self.assertGreater(quanto_suda_il_server["disk"]["total"], 0)
        self.assertGreaterEqual(quanto_suda_il_server["cpu_percent"], 0)
        self.assertLessEqual(quanto_suda_il_server["cpu_percent"], 100)
        self.assertEqual(quanto_suda_il_server["gpus"], [])

    def test_stati_http_e_redirect(self):
        risposta = self.cliente_che_rompe_le_scatole.post("/api/check", json={"urls": [self.casa_del_server_finto + stradina_del_test for stradina_del_test in ("/ok", "/broken", "/redirect")]})
        self.assertEqual(risposta.status_code, 200)
        com_e_andato_il_giro = risposta.get_json()["results"]
        self.assertEqual([vediamo_come_sta["http_status"] for vediamo_come_sta in com_e_andato_il_giro], [200, 503, 302])
        self.assertEqual([vediamo_come_sta["status"] for vediamo_come_sta in com_e_andato_il_giro], ["online", "error", "online"])

    def test_richieste_non_valide(self):
        for roba_scritta_male in (None, [], {}, {"urls": "bad"}, {"urls": [self.casa_del_server_finto] * 21}, {"urls": [42]}, {"urls": ["file:///etc/passwd"]}, {"urls": ["http://user:pass@localhost/"]}, {"urls": ["http://localhost:99999/"]}):
            with self.subTest(payload=roba_scritta_male):
                risposta = self.cliente_che_rompe_le_scatole.post("/api/check", data=json.dumps(roba_scritta_male), content_type="application/json")
                self.assertEqual(risposta.status_code, 400)
        self.assertEqual(self.cliente_che_rompe_le_scatole.post("/api/check", data="bad", content_type="text/plain").status_code, 415)
        self.assertEqual(self.cliente_che_rompe_le_scatole.post("/api/check", data="{", content_type="application/json").status_code, 400)
        self.assertEqual(self.cliente_che_rompe_le_scatole.post("/api/check", json={"urls": []}).get_json(), {"results": []})

    def test_blocco_origini_e_host_non_autorizzati(self):
        risposta = self.cliente_che_rompe_le_scatole.post("/api/check", json={"urls": []}, headers={"Origin": "https://other.example"})
        self.assertEqual(risposta.status_code, 403)
        risposta = self.cliente_che_rompe_le_scatole.post("/api/check", json={"urls": []}, headers={"Sec-Fetch-Site": "cross-site"})
        self.assertEqual(risposta.status_code, 403)
        self.assertEqual(self.cliente_che_rompe_le_scatole.get("/", headers={"Host": "other.example"}).status_code, 400)

    def test_password_per_accesso_remoto(self):
        self.assertEqual(self.cliente_che_rompe_le_scatole.get("/", environ_overrides={"REMOTE_ADDR": "192.168.1.20"}).status_code, 403)
        dashboard.app.config["DASHBOARD_PASSWORD"] = "test-password"
        self.assertEqual(self.cliente_che_rompe_le_scatole.get("/").status_code, 401)
        tu_non_puoi_entrare = base64.b64encode(b"admin:wrong").decode()
        self.assertEqual(self.cliente_che_rompe_le_scatole.get("/", headers={"Authorization": f"Basic {tu_non_puoi_entrare}"}).status_code, 401)
        tu_invece_puoi_entrare = base64.b64encode(b"admin:test-password").decode()
        self.assertEqual(self.cliente_che_rompe_le_scatole.get("/", headers={"Authorization": f"Basic {tu_invece_puoi_entrare}"}).status_code, 200)

    def test_errori_rete_e_blocco_metadata(self):
        with patch.object(dashboard.requests.Session, "get", side_effect=requests.exceptions.Timeout):
            self.assertIn("scaduto", dashboard.controlla_sito(self.casa_del_server_finto)["message"])
        with patch.object(dashboard.requests.Session, "get", side_effect=requests.exceptions.SSLError):
            self.assertIn("Certificato", dashboard.controlla_sito(self.casa_del_server_finto)["message"])
        with patch.object(dashboard.socket, "getaddrinfo", side_effect=socket.gaierror):
            self.assertEqual(dashboard.controlla_sito(self.casa_del_server_finto)["status"], "error")
        with patch.object(dashboard.requests.Session, "get") as telefonata_per_finta:
            self.assertIn("non consentita", dashboard.controlla_sito("http://169.254.169.254/")["message"])
            telefonata_per_finta.assert_not_called()

    def test_lettura_gpu_e_timeout(self):
        with patch.object(dashboard.shutil, "which", return_value="nvidia-smi"):
            with patch.object(dashboard.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, "Test GPU, 12, 512, 4096\n")):
                self.assertEqual(dashboard.leggi_dati_gpu()[0]["percent"], 12)
            with patch.object(dashboard.subprocess, "run", side_effect=subprocess.TimeoutExpired("nvidia-smi", 2)):
                self.assertEqual(dashboard.leggi_dati_gpu(), [])

    def test_configurazione_e_processi(self):
        processo_in_incognito = type("Process", (), {"info": {"pid": 999999, "name": "python3", "cmdline": ["python3", "/srv/jarvis/main.py"], "status": "running"}})()
        with tempfile.TemporaryDirectory() as nascondiglio_temporaneo:
            foglietto_dei_servizi = Path(nascondiglio_temporaneo) / "services.json"
            foglietto_dei_servizi.write_text(json.dumps({"services": [
                {"name": "Sito", "type": "http", "url": self.casa_del_server_finto + "/ok"},
                {"name": "Jarvis", "type": "process", "match": "main.py"},
                {"name": "Bot spento", "type": "process", "match": "missing.py"},
            ]}), encoding="utf-8")
            with patch.object(dashboard, "NON_TOCCARE_FILE_SERVIZI", foglietto_dei_servizi), patch.object(dashboard.psutil, "process_iter", return_value=[processo_in_incognito]), patch.object(dashboard.psutil, "net_connections", return_value=[]):
                notizie_dai_servizi = self.cliente_che_rompe_le_scatole.get("/api/services").get_json()
                self.assertEqual([come_sta_questo_tizio["status"] for come_sta_questo_tizio in notizie_dai_servizi["services"]], ["online", "online", "error"])
                self.assertEqual(notizie_dai_servizi["services"][1]["pids"], [999999])
                self.assertNotIn("cmdline", str(notizie_dai_servizi))
                foglietto_dei_servizi.write_text("bad json", encoding="utf-8")
                notizie_dai_servizi = self.cliente_che_rompe_le_scatole.get("/api/services").get_json()
                self.assertTrue(notizie_dai_servizi["warnings"])
                self.assertEqual(notizie_dai_servizi["services"], [])

    def test_permessi_porte(self):
        with patch.object(dashboard.psutil, "net_connections", side_effect=dashboard.psutil.AccessDenied):
            notizie_dai_servizi = self.cliente_che_rompe_le_scatole.get("/api/services").get_json()
        self.assertEqual(notizie_dai_servizi["listeners"], [])
        self.assertTrue(notizie_dai_servizi["warnings"])


if __name__ == "__main__":
    unittest.main()
