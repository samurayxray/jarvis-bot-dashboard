# Public demo

Live URL: https://samurayxray.github.io/jarvis-bot-dashboard/

The public demo uses sample metrics, websites, and bot processes. It never
connects to a real server or checks the addresses entered by visitors.
Visitors can add or remove addresses, view errors, simulate an outage, and reset
the demo. Demo storage is separate from the live dashboard's storage.

Build the static files on Windows:

```powershell
.venv\Scripts\python.exe scripts\build_demo.py
```

The output is in `docs/`. To preview it:

```powershell
.venv\Scripts\python.exe -m http.server 8080 --bind 127.0.0.1 --directory docs
```

Open http://127.0.0.1:8080. The Python backend is only needed for real monitoring.

GitHub Pages is configured to publish `main` and the `/docs` folder.
After changing the interface or demo data, rebuild the demo, commit the generated
files, and push to `main` to update the public version.
