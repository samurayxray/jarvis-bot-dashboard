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


NON_SPOSTARE_QUESTA_CARTELLA = Path(__file__).resolve().parent.parent

app = Flask(
    __name__,
    template_folder=str(NON_SPOSTARE_QUESTA_CARTELLA / "templates"),
    static_folder=str(NON_SPOSTARE_QUESTA_CARTELLA / "static"),
)
app.config.update(
    MAX_CONTENT_LENGTH=64 * 1024,
    DASHBOARD_PASSWORD=os.environ.get("DASHBOARD_PASSWORD", ""),
    TRUSTED_HOSTS=["localhost", "127.0.0.1", "[::1]"]
    + [tu_puoi_passare.strip() for tu_puoi_passare in os.environ.get("DASHBOARD_HOSTS", "").split(",") if tu_puoi_passare.strip()],
)
NON_ESAGERARE_CON_I_SITI = 20
NON_ASPETTARE_UNA_VITA = (3, 5)
NON_TOCCARE_FILE_SERVIZI = Path(os.environ.get("DASHBOARD_SERVICES_FILE", NON_SPOSTARE_QUESTA_CARTELLA / "services.json"))


@app.before_request
def proteggi_dashboard():
    non_toccare_password = app.config["DASHBOARD_PASSWORD"]
    if non_toccare_password:
        fammi_entrare = request.authorization
        if not fammi_entrare or fammi_entrare.type != "basic" or fammi_entrare.username != "admin" or not hmac.compare_digest(
            (fammi_entrare.password or "").encode(), non_toccare_password.encode()
        ):
            return "Accesso richiesto", 401, {"WWW-Authenticate": 'Basic realm="WebMonitor", charset="UTF-8"'}
    else:
        try:
            sei_a_casa = ipaddress.ip_address(request.remote_addr or "").is_loopback
        except ValueError:
            sei_a_casa = False
        if not sei_a_casa:
            return jsonify(error="Configura DASHBOARD_PASSWORD per accedere dalla rete."), 403

    # Le richieste JSON e il controllo dell'origine impediscono controlli da altri siti.
    if request.method == "POST":
        da_dove_sbucchi = request.headers.get("Origin")
        if request.headers.get("Sec-Fetch-Site") == "cross-site" or (
            da_dove_sbucchi and da_dove_sbucchi != request.host_url.rstrip("/")
        ):
            return jsonify(error="Origine non consentita."), 403
        if not request.is_json:
            return jsonify(error="Invia dati JSON."), 415


@app.after_request
def aggiungi_intestazioni_sicurezza(risposta):
    risposta.headers["Cache-Control"] = "no-store"
    risposta.headers["X-Content-Type-Options"] = "nosniff"
    risposta.headers["Referrer-Policy"] = "no-referrer"
    risposta.headers["Content-Security-Policy"] = (
        "default-src 'self'; script-src 'self'; style-src 'self'; "
        "connect-src 'self'; img-src 'self'; object-src 'none'; "
        "base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
    )
    return risposta


@app.get("/")
def pagina_principale():
    return render_template("index.html")


def leggi_dati_gpu():
    """NVIDIA e' opzionale: nessun driver aggiuntivo richiesto dalla dashboard."""
    dove_si_nasconde_nvidia = shutil.which("nvidia-smi")
    if not dove_si_nasconde_nvidia:
        return []
    try:
        cosa_dice_nvidia = subprocess.run(
            [dove_si_nasconde_nvidia, "--query-gpu=name,utilization.gpu,memory.used,memory.total", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=2, check=True,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        roba_delle_gpu = []
        for un_pezzetto_di_gpu in cosa_dice_nvidia.stdout.splitlines():
            come_si_chiama_la_gpu, quanto_suda_la_gpu, memoria_gia_mangiata, tutta_la_pappa_video = [campo.strip() for campo in un_pezzetto_di_gpu.rsplit(",", 3)]
            roba_delle_gpu.append({
                "name": come_si_chiama_la_gpu, "percent": float(quanto_suda_la_gpu),
                "used_mb": float(memoria_gia_mangiata), "total_mb": float(tutta_la_pappa_video),
            })
        return roba_delle_gpu
    except (OSError, subprocess.SubprocessError, ValueError):
        return []


@app.get("/api/metrics")
def leggi_risorse_server():
    roba_della_ram = psutil.virtual_memory()
    roba_del_disco = psutil.disk_usage(str(Path.cwd()))
    return jsonify(
        hostname=socket.gethostname(),
        cpu_percent=psutil.cpu_percent(interval=0.1),
        ram={"percent": roba_della_ram.percent, "used": roba_della_ram.total - roba_della_ram.available, "total": roba_della_ram.total},
        disk={"percent": roba_del_disco.percent, "used": roba_del_disco.used, "total": roba_del_disco.total},
        uptime_seconds=max(0, int(time.time() - psutil.boot_time())),
        gpus=leggi_dati_gpu(),
    )


def valida_indirizzo(dove_abita_il_sito):
    if not isinstance(dove_abita_il_sito, str) or not dove_abita_il_sito or len(dove_abita_il_sito) > 2048 or any(carattere.isspace() for carattere in dove_abita_il_sito):
        raise ValueError("Indirizzo non valido.")
    try:
        sito_passato_ai_raggi_x = urlsplit(dove_abita_il_sito)
        if sito_passato_ai_raggi_x.scheme not in ("http", "https") or not sito_passato_ai_raggi_x.hostname or sito_passato_ai_raggi_x.username is not None or sito_passato_ai_raggi_x.password is not None:
            raise ValueError("Usa un indirizzo HTTP o HTTPS senza credenziali.")
        if sito_passato_ai_raggi_x.fragment or sito_passato_ai_raggi_x.port == 0:
            raise ValueError("Rimuovi il frammento e usa una porta valida.")
        bussa_a_questa_porta = sito_passato_ai_raggi_x.port or (443 if sito_passato_ai_raggi_x.scheme == "https" else 80)
    except ValueError as qui_qualcosa_non_quadra:
        raise ValueError("Indirizzo HTTP o HTTPS non valido.") from qui_qualcosa_non_quadra
    return sito_passato_ai_raggi_x.hostname, bussa_a_questa_porta


def controlla_sito(dove_abita_il_sito):
    via_al_cronometro = time.monotonic()
    vediamo_come_sta = {"url": dove_abita_il_sito, "status": "error", "http_status": None, "latency_ms": None}
    try:
        chi_stiamo_cercando, bussa_a_questa_porta = valida_indirizzo(dove_abita_il_sito)
        # Reti locali ammesse per i bot; gli endpoint metadata/link-local sono esclusi.
        ecco_dove_abita = socket.getaddrinfo(chi_stiamo_cercando, bussa_a_questa_porta, type=socket.SOCK_STREAM)
        if not ecco_dove_abita or any(
            (numeretti_della_rete := ipaddress.ip_address(carta_identita_del_sito[4][0])).is_link_local
            or numeretti_della_rete.is_multicast or numeretti_della_rete.is_unspecified
            for carta_identita_del_sito in ecco_dove_abita
        ):
            raise ValueError("Destinazione non consentita.")
        with requests.Session() as telefono_dei_siti:
            telefono_dei_siti.trust_env = False
            with telefono_dei_siti.get(
                dove_abita_il_sito, timeout=NON_ASPETTARE_UNA_VITA, allow_redirects=False, stream=True,
                headers={"User-Agent": "WebMonitor/1.0"},
            ) as il_sito_ha_parlato:
                vediamo_come_sta["http_status"] = il_sito_ha_parlato.status_code
                vediamo_come_sta["status"] = "online" if 200 <= il_sito_ha_parlato.status_code < 400 else "error"
                vediamo_come_sta["message"] = f"HTTP {il_sito_ha_parlato.status_code}"
    except requests.exceptions.SSLError:
        vediamo_come_sta["message"] = "Certificato HTTPS non valido."
    except requests.exceptions.Timeout:
        vediamo_come_sta["message"] = "Tempo di risposta scaduto."
    except (requests.exceptions.RequestException, OSError):
        vediamo_come_sta["message"] = "Servizio non raggiungibile o nome host non risolto."
    except ValueError as qui_qualcosa_non_quadra:
        vediamo_come_sta["message"] = str(qui_qualcosa_non_quadra)
    vediamo_come_sta["latency_ms"] = round((time.monotonic() - via_al_cronometro) * 1000)
    return vediamo_come_sta


@app.post("/api/check")
def controlla_siti():
    cosa_mi_hai_mandato = request.get_json(silent=True)
    giro_dei_siti = cosa_mi_hai_mandato.get("urls") if isinstance(cosa_mi_hai_mandato, dict) else None
    if not isinstance(giro_dei_siti, list) or len(giro_dei_siti) > NON_ESAGERARE_CON_I_SITI:
        return jsonify(error=f"Invia una lista di massimo {NON_ESAGERARE_CON_I_SITI} indirizzi."), 400
    try:
        for dove_abita_il_sito in giro_dei_siti:
            valida_indirizzo(dove_abita_il_sito)
    except ValueError as qui_qualcosa_non_quadra:
        return jsonify(error=str(qui_qualcosa_non_quadra)), 400
    with ThreadPoolExecutor(max_workers=5) as squadra_dei_controlli:
        com_e_andato_il_giro = list(squadra_dei_controlli.map(controlla_sito, giro_dei_siti))
    return jsonify(results=com_e_andato_il_giro)


@app.get("/api/services")
def leggi_servizi():
    """Legge i servizi configurati e rileva le porte del server."""
    occhio_a_questa_roba = []
    roba_da_tenere_d_occhio = []
    if NON_TOCCARE_FILE_SERVIZI.exists():
        try:
            istruzioni_del_capitano = json.loads(NON_TOCCARE_FILE_SERVIZI.read_text(encoding="utf-8-sig"))
            roba_da_tenere_d_occhio = istruzioni_del_capitano["services"]
            if not isinstance(roba_da_tenere_d_occhio, list) or len(roba_da_tenere_d_occhio) > NON_ESAGERARE_CON_I_SITI:
                raise ValueError(f"Usa una lista di massimo {NON_ESAGERARE_CON_I_SITI} servizi.")
            for carta_del_servizio in roba_da_tenere_d_occhio:
                if not isinstance(carta_del_servizio, dict) or not isinstance(carta_del_servizio.get("name"), str) or not carta_del_servizio["name"].strip():
                    raise ValueError("Ogni servizio deve avere un nome.")
                if carta_del_servizio.get("type") == "http":
                    valida_indirizzo(carta_del_servizio.get("url"))
                elif carta_del_servizio.get("type") != "process" or not isinstance(carta_del_servizio.get("match"), str) or not carta_del_servizio["match"].strip():
                    raise ValueError("Usa type=http con url oppure type=process con match.")
        except (OSError, ValueError, KeyError, TypeError) as qualcuno_ha_rotto_il_json:
            roba_da_tenere_d_occhio = []
            occhio_a_questa_roba.append(f"Configurazione servizi non valida: {qualcuno_ha_rotto_il_json}")

    chi_sta_lavorando = []
    for lavoratore_di_turno in psutil.process_iter(["pid", "name", "cmdline", "status"]):
        try:
            if lavoratore_di_turno.info["pid"] != os.getpid():
                chi_sta_lavorando.append(lavoratore_di_turno.info)
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue

    def controlla_servizio_configurato(carta_del_servizio):
        if carta_del_servizio["type"] == "http":
            return {**controlla_sito(carta_del_servizio["url"]), "name": carta_del_servizio["name"], "type": "http"}
        cerchiamo_questo_tizio = carta_del_servizio["match"].strip().lower()
        # Confronta nome eseguibile e nomi dei file, senza esporre argomenti o token.
        trovati_i_colpevoli = [documenti_del_processo for documenti_del_processo in chi_sta_lavorando if documenti_del_processo["status"] not in (psutil.STATUS_ZOMBIE, psutil.STATUS_DEAD) and (
            cerchiamo_questo_tizio in (documenti_del_processo["name"] or "").lower()
            or any(cerchiamo_questo_tizio in Path(argomento).name.lower() for argomento in (documenti_del_processo["cmdline"] or [])[1:] if not argomento.startswith("-"))
        )]
        return {
            "name": carta_del_servizio["name"], "type": "process", "status": "online" if trovati_i_colpevoli else "error",
            "message": "Processo attivo (connessione Discord non verificata)." if trovati_i_colpevoli else "Processo non trovato.",
            "pids": [documenti_del_processo["pid"] for documenti_del_processo in trovati_i_colpevoli],
        }

    with ThreadPoolExecutor(max_workers=5) as squadra_dei_controlli:
        bollettino_dei_servizi = list(squadra_dei_controlli.map(controlla_servizio_configurato, roba_da_tenere_d_occhio))

    porte_con_le_orecchie = []
    come_si_chiamano_i_tizi = {documenti_del_processo["pid"]: documenti_del_processo["name"] for documenti_del_processo in chi_sta_lavorando}
    try:
        for filo_del_telefono in psutil.net_connections(kind="inet"):
            if filo_del_telefono.status != psutil.CONN_LISTEN or filo_del_telefono.pid == os.getpid():
                continue
            porte_con_le_orecchie.append({
                "address": filo_del_telefono.laddr.ip, "port": filo_del_telefono.laddr.port,
                "pid": filo_del_telefono.pid, "name": come_si_chiamano_i_tizi.get(filo_del_telefono.pid) or "Processo non visibile",
            })
    except (psutil.AccessDenied, OSError):
        occhio_a_questa_roba.append("Permessi insufficienti per elencare tutte le porte in ascolto.")
    return jsonify(
        services=bollettino_dei_servizi,
        listeners=sorted(porte_con_le_orecchie, key=lambda chi_bussa_qui: (chi_bussa_qui["port"], chi_bussa_qui["address"])),
        warnings=occhio_a_questa_roba,
    )


if __name__ == "__main__":
    qui_abita_la_dashboard = os.environ.get("DASHBOARD_HOST", "127.0.0.1")
    non_toccare_questa_porta = int(os.environ.get("DASHBOARD_PORT", "5000"))
    if qui_abita_la_dashboard not in ("127.0.0.1", "localhost", "::1") and not app.config["DASHBOARD_PASSWORD"]:
        raise SystemExit("Imposta DASHBOARD_PASSWORD prima di abilitare l'accesso dalla rete.")
    print(f"WebMonitor: http://{qui_abita_la_dashboard}:{non_toccare_questa_porta}", flush=True)
    serve(app, host=qui_abita_la_dashboard, port=non_toccare_questa_porta, threads=8)
