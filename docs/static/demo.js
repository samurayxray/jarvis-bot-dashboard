"use strict";

// Used only by the public demo. Every reading and service response is simulated.
(() => {
    let outage = false;
    const gigabyte = 1024 ** 3;
    const initialSites = [
        { name: "Example website", url: "https://website.example.com/", kind: "site" },
        { name: "Example bot health", url: "https://bot.example.com/health", kind: "bot" },
        { name: "Example unavailable service", url: "https://offline.example.com/", kind: "site" },
    ];

    function checkAddress(url, index) {
        const failed = outage || new URL(url).hostname === "offline.example.com";
        return {
            url,
            status: failed ? "error" : "online",
            http_status: failed ? 503 : 200,
            latency_ms: 35 + index * 12,
            message: `HTTP ${failed ? 503 : 200} (demo)`,
        };
    }

    window.webMonitorDemo = {
        initialSites,
        async request(path, options = {}) {
            await new Promise((resolve) => setTimeout(resolve, 200));
            if (path === "/api/metrics") {
                return {
                    hostname: "demo-server",
                    cpu_percent: outage ? 89.6 : 26.4,
                    ram: { percent: outage ? 91.2 : 42.5, used: (outage ? 14.6 : 6.8) * gigabyte, total: 16 * gigabyte },
                    disk: { percent: 38, used: 190 * gigabyte, total: 500 * gigabyte },
                    uptime_seconds: 432000,
                    gpus: [{ name: "Example NVIDIA GPU (demo)", percent: outage ? 77 : 18, used_mb: 1536, total_mb: 8192 }],
                };
            }
            if (path === "/api/check") {
                const { urls } = JSON.parse(options.body);
                return { results: urls.map(checkAddress) };
            }
            if (path === "/api/services") {
                return {
                    services: [
                        { ...checkAddress(initialSites[0].url, 0), name: "Example website", type: "http" },
                        { ...checkAddress(initialSites[1].url, 1), name: "Example bot health", type: "http" },
                        {
                            name: "Example bot process", type: "process", status: outage ? "error" : "online",
                            message: outage ? "Processo demo non trovato." : "Processo demo attivo; connessione Discord non verificata.",
                            pids: outage ? [] : [2401],
                        },
                    ],
                    listeners: outage ? [] : [
                        { name: "example-web", address: "127.0.0.1", port: 8000, pid: 2400 },
                        { name: "example-bot", address: "127.0.0.1", port: 9000, pid: 2401 },
                    ],
                    warnings: [],
                };
            }
            throw new Error("Controllo non disponibile nella demo.");
        },
    };

    document.getElementById("demo-outage").addEventListener("click", (event) => {
        outage = !outage;
        event.currentTarget.textContent = outage ? "Ripristina servizi demo" : "Simula guasto";
        event.currentTarget.setAttribute("aria-pressed", String(outage));
        document.getElementById("refresh").click();
    });
    document.getElementById("demo-reset").addEventListener("click", () => {
        try {
            localStorage.removeItem("webmonitor-demo:sites");
            localStorage.removeItem("webmonitor-demo:monitor-errors");
            location.reload();
        } catch {
            document.getElementById("notice").textContent = "Impossibile reimpostare i dati salvati in questo browser.";
        }
    });
})();
