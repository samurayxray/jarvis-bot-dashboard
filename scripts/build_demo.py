"""Build the static public demo: python scripts/build_demo.py."""

from pathlib import Path
import shutil


PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEMO_FOLDER = PROJECT_ROOT / "docs"


def build_demo():
    demo_assets = DEMO_FOLDER / "static"
    demo_assets.mkdir(parents=True, exist_ok=True)
    for filename in ("style.css", "script.js", "demo.js", "favicon.svg"):
        shutil.copyfile(PROJECT_ROOT / "static" / filename, demo_assets / filename)

    page = (PROJECT_ROOT / "templates" / "index.html").read_text(encoding="utf-8-sig")
    page = page.replace('href="/static/', 'href="./static/').replace('src="/static/', 'src="./static/')
    page = page.replace("<title>WebMonitor · Jarvis</title>", "<title>WebMonitor · Interactive demo</title>")
    page = page.replace(
        '<script src="./static/script.js" defer></script>',
        '<script src="./static/demo.js" defer></script>\n    <script src="./static/script.js" defer></script>',
    )
    page = page.replace(
        "    <main>",
        '    <aside class="demo-banner" aria-label="Demo information">\n'
        '        <div><strong>Interactive demo</strong><p>All metrics and service checks use sample data. '
        'No live server is connected. Added URLs are simulated too.</p></div>\n'
        '        <div class="actions"><button id="demo-outage" class="secondary" aria-pressed="false">Simula guasto</button>'
        '<button id="demo-reset" class="secondary">Reimposta demo</button></div>\n'
        '    </aside>\n    <main>',
    )
    page = page.replace(
        "Controlli definiti nel file services.json sul server. Risorse e servizi si riferiscono alla macchina che esegue la dashboard.",
        "Example services with simulated responses. Try the outage button to see how the dashboard handles errors.",
    ).replace(
        "Controlli ogni 30 secondi dal server. Per un bot usa il suo endpoint HTTP di salute, senza token Discord.",
        "Add or remove addresses to try the controls. All checks on this public demo are simulated.",
    )
    (DEMO_FOLDER / "index.html").write_text(page, encoding="utf-8")
    (DEMO_FOLDER / ".nojekyll").touch()
    print(f"Public demo built in {DEMO_FOLDER}")


if __name__ == "__main__":
    build_demo()
