# WebMonitor / Jarvis — simple guide

[Try the interactive demo](https://samurayxray.github.io/jarvis-bot-dashboard/)
— sample data only. The public demo does not connect to a real server.

Run the dashboard **on the server **. You can then
open the page from your PC: you will see your PC's data.

## 1. to starte it

Open a terminal in the project folder:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python app.py
```

If the `venv` module is missing, install it with `sudo apt install python3-venv`.
In Kali's browser, open **http://127.0.0.1:5000**. Press Ctrl+C to stop the server.
The default port is 5000. To change it:

```bash
DASHBOARD_PORT=5050 python app.py
```

Jarvis keeps using its own ports. The dashboard does not start, stop, or modify
its processes. Run it as the same user as Jarvis to see more process information.
You do not need to run everything as root.

## 2. Open it from your PC

The simplest way is an SSH tunnel. In your PC's terminal, run the following,
replacing `KALI_USER` and `KALI_IP` with your actual values:

```bash
ssh -N -L 5050:127.0.0.1:5000 KALI_USER@KALI_IP
```

Keep both this terminal and the dashboard on Kali running. On your PC, visit
**http://127.0.0.1:5050**. You do not need to expose additional dashboard ports
on the network. Any `127.0.0.1` addresses entered for checks refer to **Kali**,
because the HTTP checks run in the backend on Kali.

To access `http://KALI_IP:5000` directly on your network instead:

```bash
export DASHBOARD_HOST=0.0.0.0
export DASHBOARD_HOSTS=KALI_IP
read -rsp 'Dashboard password: ' DASHBOARD_PASSWORD; echo
export DASHBOARD_PASSWORD
python app.py
```

Replace `KALI_IP` before running the commands. The browser will ask for the
username `admin` and your chosen password. `DASHBOARD_HOSTS` also accepts multiple
comma-separated hostnames, without a scheme or port. Network access requires
a password. For Internet access, use HTTPS through a reverse proxy or the SSH
tunnel: Basic authentication passwords are not encrypted over HTTP.

## 3. Connect your websites and the Jarvis bot

Listening TCP ports are detected automatically in the **Porte in ascolto
rilevate sul server** section (listening ports detected on the server).
An open port does not prove that a website responds correctly; configure
HTTP checks to verify that.

Edit `services.json` on Kali. This is an example: **replace the addresses,
ports, and script name with your actual values**. Do not paste Discord tokens:

```json
{
  "services": [
    {
      "name": "Jarvis website",
      "type": "http",
      "url": "http://127.0.0.1:8000/"
    },
    {
      "name": "Jarvis bot health",
      "type": "http",
      "url": "http://127.0.0.1:8000/health"
    },
    {
      "name": "Jarvis process",
      "type": "process",
      "match": "jarvis.py"
    }
  ]
}
```

`match` performs a case-insensitive search in the executable name and the
filenames/arguments of each process. Choose a specific name: `python` would
also match other Python programs. A running process does not prove that the
bot is connected to Discord. To verify that, the bot needs a health endpoint
that returns HTTP 200 when it is working and HTTP 503 when it is disconnected.
This project does not modify Jarvis's code or create that endpoint for it.

The file is reloaded on each check, so you do not need to restart the dashboard.
The initial file is empty because the actual addresses are not available yet.
To find processes and ports on Kali, use `ss -ltnp` and `ps -ef`.

You can add other addresses using **Aggiungi sito o bot** (add website or bot).
These are saved in your browser; `services.json` stays on the server and is
shared across browsers. Addresses saved by the first version are recovered
automatically. You can configure up to 20 checks in the file and add another
20 addresses in the browser. The interface currently uses Italian labels.

## 4. What it checks

- CPU, RAM, disk usage on the partition containing the working directory,
  and uptime: every 5 seconds.
- NVIDIA GPU usage and video memory when `nvidia-smi` is available. Otherwise,
  the dashboard reports that the data is unavailable. AMD and Intel support
  is not implemented.
- HTTP/HTTPS websites, response times, and status codes: every 30 seconds or
  when you click **Aggiorna ora** (refresh now). HTTP 200–399 means online;
  HTTP 400–599 or a network failure means an error.
- Redirects are reported as reachable, but their destinations are not followed.
  HTTPS certificates are verified. Credentials are not allowed in URLs.
- Configured processes and listening TCP ports visible to the current user.
- The latest 50 error events for browser-added addresses, saved in the browser.
  An ongoing error does not add a new entry on every check. **Cancella cronologia**
  (clear history) removes the events without changing the current service status.

Checks run while the page is open. This is not a background alert service that
keeps recording events after the browser is closed. Websites behind virtual
hosts must be configured using their correct domain names.

## 5. Files and verification

| File | Contents |
| --- | --- |
| `app.py` | Backend, metrics, HTTP/process checks, and access control |
| `services.json` | Actual services to monitor on Kali |
| `templates/index.html` | Dashboard page |
| `static/script.js` | Buttons, updates, and browser storage |
| `static/style.css` | Desktop and mobile styles |
| `requirements.txt` | Python dependencies |
| `test_app.py` | Backend tests |

To check the code:

```bash
python -m unittest -v
```

If Node.js is installed, you can also check JavaScript syntax:

```bash
node --check static/script.js
```

To try it on Windows, create the environment with `python -m venv .venv`,
then run `.venv\Scripts\python.exe -m pip install -r requirements.txt`
and `.venv\Scripts\python.exe app.py`.

The server uses Waitress without the Flask debugger. References:
[Flask deployment](https://flask.palletsprojects.com/en/stable/tutorial/deploy/)
and [psutil metrics](https://psutil.readthedocs.io/stable/).

Verification in this Windows environment: 10 automated backend tests and
26 browser checks passed; JavaScript syntax and dependencies were checked.
Browser testing used Playwright CLI (the Browser plugin was unavailable) at
`http://127.0.0.1:5000`, with 1440×1100 and 390×844 viewports. Checks covered
the page, metrics, adding addresses, duplicates, deletion, persistence, errors,
recovery, and the ports table. There were no JavaScript exceptions; the HTTP 503
responses used to test unavailability were simulated. Desktop and mobile
screenshots were inspected visually. Connecting to your Kali machine and real
Jarvis endpoints requires the configuration above and was not tested from
this environment.
