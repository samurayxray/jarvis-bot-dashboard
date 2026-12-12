"use strict";

const byId = (id) => document.getElementById(id);
const modal = byId("modal");
const MAX_SITES = 20;
const results = new Map();
const storageKey = (name) => window.webMonitorDemo ? `webmonitor-demo:${name}` : name;
let sites = [];
let errorLog = [];
let checking = false;
let metricsLoading = false;
let servicesLoading = false;
let checkAgain = false;

function normalizeUrl(value) {
    const url = new URL(value.trim());
    if (!["http:", "https:"].includes(url.protocol) || url.username || url.password || url.port === "0") {
        throw new Error("Usa HTTP o HTTPS senza credenziali e con una porta valida.");
    }
    url.hash = "";
    return url.href;
}

function loadSavedData() {
    try {
        const saved = JSON.parse(localStorage.getItem(storageKey("sites")) || JSON.stringify(window.webMonitorDemo?.initialSites || []));
        if (!Array.isArray(saved)) throw new Error("Lista non valida");
        // Compatibilita' con gli indirizzi salvati dalla prima versione.
        for (const entry of saved.slice(0, MAX_SITES)) {
            try {
                const url = normalizeUrl(typeof entry === "string" ? entry : entry.url);
                if (!sites.some((site) => site.url === url)) {
                    sites.push({ url, name: String(entry.name || "").slice(0, 80), kind: entry.kind === "bot" ? "bot" : "site" });
                }
            } catch { /* Ignora soltanto le voci non valide. */ }
        }
        const savedLog = JSON.parse(localStorage.getItem(storageKey("monitor-errors")) || "[]");
        if (Array.isArray(savedLog)) {
            errorLog = savedLog.filter((item) => item && typeof item.url === "string" && typeof item.message === "string" && Number.isFinite(item.time)).slice(0, 50);
        }
    } catch {
        byId("notice").textContent = "Dati salvati non leggibili. Puoi aggiungere nuovamente gli indirizzi.";
    }
}

function saveData() {
    try {
        localStorage.setItem(storageKey("sites"), JSON.stringify(sites));
        localStorage.setItem(storageKey("monitor-errors"), JSON.stringify(errorLog));
    } catch {
        byId("notice").textContent = "Salvataggio nel browser non disponibile: le modifiche dureranno fino alla chiusura della pagina.";
    }
}

function textElement(tag, text, className = "") {
    const element = document.createElement(tag);
    element.textContent = text;
    element.className = className;
    return element;
}

function renderSites() {
    const container = byId("sites");
    container.replaceChildren();
    byId("total").textContent = sites.length;
    byId("online").textContent = sites.filter((site) => results.get(site.url)?.status === "online").length;
    if (!sites.length) container.append(textElement("p", "Nessun indirizzo aggiunto. Usa “Aggiungi sito o bot” per iniziare.", "empty"));
    for (const site of sites) {
        const result = results.get(site.url);
        const card = textElement("article", "", "site-card");
        const content = textElement("div", "", "site-content");
        content.append(textElement("h3", site.name || new URL(site.url).hostname));
        const link = textElement("a", site.url);
        link.href = site.url;
        link.target = "_blank";
        link.rel = "noopener noreferrer";
        const status = textElement("p", result ? `${result.status === "online" ? "Online" : "Errore"} · ${result.message} · ${result.latency_ms} ms` : "In attesa del controllo…", result?.status === "online" ? "success" : result ? "error" : "muted");
        content.append(link, textElement("small", site.kind === "bot" ? "Bot · controllo HTTP" : "Sito web"), status);
        const deleteButton = textElement("button", "Elimina", "delete-site");
        deleteButton.setAttribute("aria-label", `Elimina ${site.name || site.url}`);
        deleteButton.addEventListener("click", () => {
            sites = sites.filter((entry) => entry.url !== site.url);
            results.delete(site.url);
            saveData();
            renderSites();
        });
        card.append(content, deleteButton);
        container.append(card);
    }
}

function renderErrors() {
    byId("errors").textContent = errorLog.length;
    byId("error-log").replaceChildren();
    for (const error of errorLog) {
        byId("error-log").append(textElement("li", `${new Date(error.time).toLocaleString("it-IT")} · ${error.url} · ${error.message}`));
    }
    if (!errorLog.length) byId("error-log").append(textElement("li", "Nessun errore registrato.", "muted"));
}

async function api(path, options = {}) {
    if (window.webMonitorDemo) return window.webMonitorDemo.request(path, options);
    const response = await fetch(path, { ...options, signal: AbortSignal.timeout(60000), cache: "no-store" });
    if (!response.ok) {
        const data = await response.json().catch(() => ({}));
        throw new Error(data.error || `Dashboard non disponibile (HTTP ${response.status}).`);
    }
    return response.json();
}

async function refreshSites() {
    if (checking) { checkAgain = true; return; }
    if (!sites.length) return;
    checking = true;
    byId("refresh").disabled = true;
    byId("checks-error").textContent = "";
    byId("last-check").textContent = "Controllo in corso…";
    try {
        const data = await api("/api/check", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ urls: sites.map((site) => site.url) }) });
        for (const result of data.results) {
            if (!sites.some((site) => site.url === result.url)) continue;
            if (result.status === "error" && results.get(result.url)?.status !== "error") {
                errorLog.unshift({ url: result.url, message: result.message, time: Date.now() });
            }
            results.set(result.url, result);
        }
        errorLog = errorLog.slice(0, 50);
        saveData();
        byId("last-check").textContent = `Ultimo controllo: ${new Date().toLocaleTimeString("it-IT")}. Aggiornamento ogni 30 secondi.`;
    } catch (error) {
        results.clear();
        byId("checks-error").textContent = `Controllo non riuscito: ${error.message}`;
        byId("last-check").textContent = "Stato attuale sconosciuto. Nuovo tentativo al prossimo aggiornamento.";
    } finally {
        checking = false;
        byId("refresh").disabled = false;
        renderSites();
        renderErrors();
        if (checkAgain) { checkAgain = false; refreshSites(); }
    }
}

function size(bytes) { return `${(bytes / 1024 ** 3).toFixed(1)} GB`; }

async function refreshMetrics() {
    if (metricsLoading) return;
    metricsLoading = true;
    try {
        const data = await api("/api/metrics");
        byId("metrics-error").textContent = "";
        byId("hostname").textContent = data.hostname;
        const hours = Math.floor(data.uptime_seconds / 3600);
        byId("server-info").textContent = `Acceso da ${Math.floor(hours / 24)} giorni e ${hours % 24} ore · Risorse aggiornate alle ${new Date().toLocaleTimeString("it-IT")} (ogni 5 secondi).`;
        for (const [id, value] of [["cpu", data.cpu_percent], ["ram", data.ram.percent], ["disk", data.disk.percent]]) {
            byId(id).textContent = `${value.toFixed(1)}%`;
            byId(`${id}-bar`).value = value;
        }
        for (const id of ["ram", "disk"]) byId(`${id}-detail`).textContent = `${size(data[id].used)} / ${size(data[id].total)}`;
        byId("gpu").replaceChildren();
        for (const gpu of data.gpus) {
            byId("gpu").append(textElement("p", gpu.name), textElement("p", `${gpu.percent}% · ${gpu.used_mb} / ${gpu.total_mb} MB`));
        }
        if (!data.gpus.length) byId("gpu").textContent = "Non disponibile: GPU NVIDIA o nvidia-smi non rilevati, oppure dati non supportati.";
    } catch (error) {
        byId("metrics-error").textContent = `Risorse non disponibili: ${error.message}`;
        byId("server-info").textContent = "Dati del server non aggiornati.";
        for (const id of ["cpu", "ram", "disk"]) { byId(id).textContent = "—"; byId(`${id}-bar`).value = 0; }
        for (const id of ["ram-detail", "disk-detail", "gpu"]) byId(id).textContent = "Dati non disponibili.";
    } finally { metricsLoading = false; }
}

async function refreshServerServices() {
    if (servicesLoading) return;
    servicesLoading = true;
    try {
        const data = await api("/api/services");
        byId("services-error").textContent = data.warnings.join(" ");
        const container = byId("server-services");
        container.replaceChildren();
        for (const service of data.services) {
            const card = textElement("article", "", "site-card");
            const content = textElement("div", "", "site-content");
            content.append(textElement("h3", service.name), textElement("p", `${service.status === "online" ? "Attivo" : "Errore"} · ${service.message}`, service.status === "online" ? "success" : "error"));
            content.append(textElement("small", service.type === "http" ? `${service.url} · ${service.latency_ms} ms` : `PID: ${service.pids.join(", ") || "—"}`));
            card.append(content);
            container.append(card);
        }
        if (!data.services.length) container.append(textElement("p", "Nessun controllo configurato. Aggiungi i siti e il processo Jarvis in services.json; le porte rilevate sono elencate qui sotto.", "empty"));
        byId("listeners").replaceChildren();
        for (const listener of data.listeners) {
            const row = document.createElement("tr");
            for (const value of [listener.name, listener.address, listener.port, listener.pid ?? "—"]) row.append(textElement("td", value));
            byId("listeners").append(row);
        }
        if (!data.listeners.length) {
            const cell = textElement("td", "Nessuna porta visibile con i permessi attuali.");
            cell.colSpan = 4;
            const row = document.createElement("tr");
            row.append(cell);
            byId("listeners").append(row);
        }
    } catch (error) {
        byId("services-error").textContent = `Servizi non aggiornati: ${error.message}`;
        byId("server-services").replaceChildren(textElement("p", "Stato dei servizi sconosciuto.", "empty"));
        byId("listeners").replaceChildren();
    } finally { servicesLoading = false; }
}

byId("add-site").addEventListener("click", () => {
    byId("site-form").reset();
    byId("url-error").textContent = "";
    modal.showModal();
    byId("site-url").focus();
});
byId("cancel-site").addEventListener("click", () => modal.close());
byId("site-form").addEventListener("submit", (event) => {
    event.preventDefault();
    try {
        const url = normalizeUrl(byId("site-url").value);
        if (sites.length >= MAX_SITES) throw new Error(`Puoi monitorare al massimo ${MAX_SITES} indirizzi aggiunti.`);
        if (sites.some((site) => site.url === url)) throw new Error("Indirizzo già presente.");
        sites.push({ url, name: byId("site-name").value.trim(), kind: byId("site-kind").value });
        saveData();
        renderSites();
        modal.close();
        refreshSites();
    } catch (error) {
        byId("url-error").textContent = error instanceof TypeError ? "Inserisci un indirizzo completo, per esempio http://127.0.0.1:8000/health." : error.message;
    }
});
byId("clear-errors").addEventListener("click", () => { errorLog = []; saveData(); renderErrors(); });
byId("refresh").addEventListener("click", () => { refreshSites(); refreshMetrics(); refreshServerServices(); });

loadSavedData();
renderSites();
renderErrors();
refreshSites();
refreshMetrics();
refreshServerServices();
setInterval(refreshMetrics, 5000);
setInterval(() => { refreshSites(); refreshServerServices(); }, 30000);
