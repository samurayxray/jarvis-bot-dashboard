"""Dashboard locale per risorse del server e servizi HTTP."""

import hmac
import ipaddress
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit

from flask import Flask, jsonify, render_template, request
import psutil
import requests
from waitress import serve


app = Flask(__name__)
app.config.update(
    MAX_CONTENT_LENGTH=64 * 1024,
    DASHBOARD_PASSWORD=os.environ.get("DASHBOARD_PASSWORD", ""),
    TRUSTED_HOSTS=["localhost", "127.0.0.1", "[::1]"]
    + [trusted_host.strip() for trusted_host in os.environ.get("DASHBOARD_HOSTS", "").split(",") if trusted_host.strip()],
)
MAX_SITES = 20
CHECK_TIMEOUT = (3, 5)
SERVICES_FILE = Path(os.environ.get("DASHBOARD_SERVICES_FILE", Path(__file__).with_name("services.json")))


@app.before_request
def protect_dashboard():
    dashboard_password = app.config["DASHBOARD_PASSWORD"]
    if dashboard_password:
        credentials = request.authorization
        if not credentials or credentials.type != "basic" or credentials.username != "admin" or not hmac.compare_digest(
            (credentials.password or "").encode(), dashboard_password.encode()
        ):
            return "Accesso richiesto", 401, {"WWW-Authenticate": 'Basic realm="WebMonitor", charset="UTF-8"'}
    else:
        try:
            is_local_request = ipaddress.ip_address(request.remote_addr or "").is_loopback
        except ValueError:
            is_local_request = False
        if not is_local_request:
            return jsonify(error="Configura DASHBOARD_PASSWORD per accedere dalla rete."), 403

    # Le richieste JSON e il controllo dell'origine impediscono controlli da altri siti.
    if request.method == "POST":
        request_origin = request.headers.get("Origin")
        if request.headers.get("Sec-Fetch-Site") == "cross-site" or (
            request_origin and request_origin != request.host_url.rstrip("/")
        ):
            return jsonify(error="Origine non consentita."), 403
        if not request.is_json:
            return jsonify(error="Invia dati JSON."), 415


@app.after_request
def security_headers(response):
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; script-src 'self'; style-src 'self'; "
        "connect-src 'self'; img-src 'self'; object-src 'none'; "
        "base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
    )
    return response


@app.get("/")
def index():
    return render_template("index.html")


def gpu_stats():
    """NVIDIA e' opzionale: nessun driver aggiuntivo richiesto dalla dashboard."""
    nvidia_smi_path = shutil.which("nvidia-smi")
    if not nvidia_smi_path:
        return []
    try:
        command_result = subprocess.run(
            [nvidia_smi_path, "--query-gpu=name,utilization.gpu,memory.used,memory.total", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=2, check=True,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        gpu_readings = []
        for gpu_line in command_result.stdout.splitlines():
            gpu_name, gpu_usage_percent, memory_used_mb, memory_total_mb = [field.strip() for field in gpu_line.rsplit(",", 3)]
            gpu_readings.append({
                "name": gpu_name, "percent": float(gpu_usage_percent),
                "used_mb": float(memory_used_mb), "total_mb": float(memory_total_mb),
            })
        return gpu_readings
    except (OSError, subprocess.SubprocessError, ValueError):
        return []


@app.get("/api/metrics")
def metrics():
    memory_stats = psutil.virtual_memory()
    disk_stats = psutil.disk_usage(str(Path.cwd()))
    return jsonify(
        hostname=socket.gethostname(),
        cpu_percent=psutil.cpu_percent(interval=0.1),
        ram={"percent": memory_stats.percent, "used": memory_stats.total - memory_stats.available, "total": memory_stats.total},
        disk={"percent": disk_stats.percent, "used": disk_stats.used, "total": disk_stats.total},
        uptime_seconds=max(0, int(time.time() - psutil.boot_time())),
        gpus=gpu_stats(),
    )


def validate_url(site_url):
    if not isinstance(site_url, str) or not site_url or len(site_url) > 2048 or any(character.isspace() for character in site_url):
        raise ValueError("Indirizzo non valido.")
    try:
        parsed_url = urlsplit(site_url)
        if parsed_url.scheme not in ("http", "https") or not parsed_url.hostname or parsed_url.username is not None or parsed_url.password is not None:
            raise ValueError("Usa un indirizzo HTTP o HTTPS senza credenziali.")
        if parsed_url.fragment or parsed_url.port == 0:
            raise ValueError("Rimuovi il frammento e usa una porta valida.")
        target_port = parsed_url.port or (443 if parsed_url.scheme == "https" else 80)
    except ValueError as validation_error:
        raise ValueError("Indirizzo HTTP o HTTPS non valido.") from validation_error
    return parsed_url.hostname, target_port


def check_site(site_url):
    check_started_at = time.monotonic()
    check_result = {"url": site_url, "status": "error", "http_status": None, "latency_ms": None}
    try:
        target_host, target_port = validate_url(site_url)
        # Reti locali ammesse per i bot; gli endpoint metadata/link-local sono esclusi.
        resolved_addresses = socket.getaddrinfo(target_host, target_port, type=socket.SOCK_STREAM)
        if not resolved_addresses or any(
            (resolved_ip := ipaddress.ip_address(address_info[4][0])).is_link_local
            or resolved_ip.is_multicast or resolved_ip.is_unspecified
            for address_info in resolved_addresses
        ):
            raise ValueError("Destinazione non consentita.")
        with requests.Session() as http_session:
            http_session.trust_env = False
            with http_session.get(
                site_url, timeout=CHECK_TIMEOUT, allow_redirects=False, stream=True,
                headers={"User-Agent": "WebMonitor/1.0"},
            ) as http_response:
                check_result["http_status"] = http_response.status_code
                check_result["status"] = "online" if 200 <= http_response.status_code < 400 else "error"
                check_result["message"] = f"HTTP {http_response.status_code}"
    except requests.exceptions.SSLError:
        check_result["message"] = "Certificato HTTPS non valido."
    except requests.exceptions.Timeout:
        check_result["message"] = "Tempo di risposta scaduto."
    except (requests.exceptions.RequestException, OSError):
        check_result["message"] = "Servizio non raggiungibile o nome host non risolto."
    except ValueError as validation_error:
        check_result["message"] = str(validation_error)
    check_result["latency_ms"] = round((time.monotonic() - check_started_at) * 1000)
    return check_result


@app.post("/api/check")
def check():
    request_data = request.get_json(silent=True)
    site_urls = request_data.get("urls") if isinstance(request_data, dict) else None
    if not isinstance(site_urls, list) or len(site_urls) > MAX_SITES:
        return jsonify(error=f"Invia una lista di massimo {MAX_SITES} indirizzi."), 400
    try:
        for site_url in site_urls:
            validate_url(site_url)
    except ValueError as validation_error:
        return jsonify(error=str(validation_error)), 400
    with ThreadPoolExecutor(max_workers=5) as check_workers:
        check_results = list(check_workers.map(check_site, site_urls))
    return jsonify(results=check_results)


@app.get("/api/services")
def services():
    """Legge la configurazione su Kali e rileva le porte, senza modificare Jarvis."""
    service_warnings = []
    configured_services = []
    if SERVICES_FILE.exists():
        try:
            config_data = json.loads(SERVICES_FILE.read_text(encoding="utf-8-sig"))
            configured_services = config_data["services"]
            if not isinstance(configured_services, list) or len(configured_services) > MAX_SITES:
                raise ValueError(f"Usa una lista di massimo {MAX_SITES} servizi.")
            for service_config in configured_services:
                if not isinstance(service_config, dict) or not isinstance(service_config.get("name"), str) or not service_config["name"].strip():
                    raise ValueError("Ogni servizio deve avere un nome.")
                if service_config.get("type") == "http":
                    validate_url(service_config.get("url"))
                elif service_config.get("type") != "process" or not isinstance(service_config.get("match"), str) or not service_config["match"].strip():
                    raise ValueError("Usa type=http con url oppure type=process con match.")
        except (OSError, ValueError, KeyError, TypeError) as config_error:
            configured_services = []
            service_warnings.append(f"Configurazione servizi non valida: {config_error}")

    process_list = []
    for system_process in psutil.process_iter(["pid", "name", "cmdline", "status"]):
        try:
            if system_process.info["pid"] != os.getpid():
                process_list.append(system_process.info)
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue

    def check_configured(service_config):
        if service_config["type"] == "http":
            return {**check_site(service_config["url"]), "name": service_config["name"], "type": "http"}
        process_pattern = service_config["match"].strip().lower()
        # Confronta nome eseguibile e nomi dei file, senza esporre argomenti o token.
        matching_processes = [process_info for process_info in process_list if process_info["status"] not in (psutil.STATUS_ZOMBIE, psutil.STATUS_DEAD) and (
            process_pattern in (process_info["name"] or "").lower()
            or any(process_pattern in Path(argument).name.lower() for argument in (process_info["cmdline"] or [])[1:] if not argument.startswith("-"))
        )]
        return {
            "name": service_config["name"], "type": "process", "status": "online" if matching_processes else "error",
            "message": "Processo attivo (connessione Discord non verificata)." if matching_processes else "Processo non trovato.",
            "pids": [process_info["pid"] for process_info in matching_processes],
        }

    with ThreadPoolExecutor(max_workers=5) as check_workers:
        service_results = list(check_workers.map(check_configured, configured_services))

    listening_ports = []
    process_names = {process_info["pid"]: process_info["name"] for process_info in process_list}
    try:
        for network_connection in psutil.net_connections(kind="inet"):
            if network_connection.status != psutil.CONN_LISTEN or network_connection.pid == os.getpid():
                continue
            listening_ports.append({
                "address": network_connection.laddr.ip, "port": network_connection.laddr.port,
                "pid": network_connection.pid, "name": process_names.get(network_connection.pid) or "Processo non visibile",
            })
    except (psutil.AccessDenied, OSError):
        service_warnings.append("Permessi insufficienti per elencare tutte le porte in ascolto.")
    return jsonify(
        services=service_results,
        listeners=sorted(listening_ports, key=lambda listener_info: (listener_info["port"], listener_info["address"])),
        warnings=service_warnings,
    )


if __name__ == "__main__":
    listen_host = os.environ.get("DASHBOARD_HOST", "127.0.0.1")
    listen_port = int(os.environ.get("DASHBOARD_PORT", "5000"))
    if listen_host not in ("127.0.0.1", "localhost", "::1") and not app.config["DASHBOARD_PASSWORD"]:
        raise SystemExit("Imposta DASHBOARD_PASSWORD prima di abilitare l'accesso dalla rete.")
    print(f"WebMonitor: http://{listen_host}:{listen_port}", flush=True)
    serve(app, host=listen_host, port=listen_port, threads=8)
