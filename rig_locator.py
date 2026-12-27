"""Rig Locator: a small program on your own computer that connects the page to the database.

Start it with start.bat, or:  python rig_locator.py
Needs only Python 3.9 or newer.
"""
import datetime
import json
import os
import re
import shutil
import sqlite3
import sys
import threading
import urllib.request
import webbrowser
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

sys.dont_write_bytecode = True  # no __pycache__ folders in OneDrive
HERE = Path(__file__).resolve().parent
# create_database.py is found by name, so the project folders can be rearranged
for script in HERE.parent.rglob("create_database.py"):
    sys.path.append(str(script.parent))
import create_database as base  # noqa: E402
import storage  # noqa: E402

PORT = int(os.environ.get("RIG_LOCATOR_PORT", 8766))
URL = f"http://127.0.0.1:{PORT}/"
# The live database stays outside OneDrive, because syncing an open database can damage it.
DATA = Path(os.environ.get("RIG_LOCATOR_DATA")
            or Path(os.environ.get("LOCALAPPDATA") or Path.home() / ".local/share") / "RigLocator")
DB = DATA / "rig_locator.db"
KEEP_BACKUPS = 20
MAX_BODY = 50 * 1024 * 1024
LOCK = threading.Lock()  # one change at a time

FILES = {"index.html": "text/html", "style.css": "text/css", "app.js": "text/javascript", "data.js": "text/javascript",
         "theme.js": "text/javascript", "xlsx.full.min.js": "text/javascript", "database.js": "text/javascript"}
# The page's own words about where things are saved, corrected for this version
WORDING = {"It's remembered in this browser.": "It's saved in the database.",
           "They're remembered in this browser": "They're saved in the database",
           "This memory stays in this browser:": "This memory stays in the database on this computer:",
           "Your files stay in your browser.": "Your data stays in the database on this computer."}


# ---------- database ----------
@contextmanager
def db():
    con = sqlite3.connect(DB, timeout=10)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    try:
        with LOCK, con:  # saves everything, or nothing if there is an error
            yield con
    finally:
        con.close()


def prepare_database():
    DATA.mkdir(parents=True, exist_ok=True)
    if not DB.exists():
        try:
            shutil.copy(base.find_file("rig_locator.db"), DB)
        except FileNotFoundError:
            base.create(DB)
    else:
        backup("start")
    schema = base.find_file("schema.sql").read_text(encoding="utf-8")
    with db() as con:
        con.executescript(schema)  # adds tables that an older database doesn't have
        storage.refresh_built_in(con)


def backup(reason):
    """Copy the database to the backups folder and keep the newest ones."""
    folder = DATA / "backups"
    folder.mkdir(exist_ok=True)
    source = sqlite3.connect(DB)
    target = sqlite3.connect(folder / f"rig_locator {datetime.datetime.now():%Y-%m-%d %H-%M-%S-%f} {reason}.db")
    try:
        source.backup(target)
    finally:
        source.close()
        target.close()
    for old in sorted(folder.glob("rig_locator *.db"))[:-KEEP_BACKUPS]:
        old.unlink()


# ---------- the page ----------
def page_file(name):
    data = base.find_file(name).read_bytes()
    if name != "index.html":
        return data
    html = data.decode("utf-8")
    for old, new in WORDING.items():
        html = html.replace(old, new)
    # The saved data must be there before the page's own code starts
    html, before = re.subn(r'(<script src="[^"]*data\.js"></script>)',
                           r'<script src="/saved-data.js"></script><script src="/database.js"></script>\1', html)
    html, after = re.subn(r'(<script src="[^"]*app\.js"></script>)', r"\1<script>rigLocatorReady()</script>", html)
    if before != 1 or after != 1:
        raise RuntimeError("index.html doesn't have the expected links to data.js and app.js.")
    return html.encode("utf-8")


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass  # keep the window quiet

    def reply(self, body, kind="application/json", status=200):
        if not isinstance(body, bytes):
            body = json.dumps(body).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.end_headers()
        self.wfile.write(body)

    def from_this_app(self):
        """Refuse other websites that try to reach this program through the browser."""
        return (self.headers.get("Host") in (f"127.0.0.1:{PORT}", f"localhost:{PORT}")
                and self.headers.get("Origin", "http://" + self.headers.get("Host", "")) == "http://" + self.headers.get("Host", "")
                and self.headers.get("Sec-Fetch-Site", "none") in ("same-origin", "none"))

    def handle_request(self):
        path = unquote(urlsplit(self.path).path)
        # Opening the page from a link elsewhere is fine; the data behind it is only for the page itself
        is_page = self.command == "GET" and path in ("/", "/index.html", "/api/ping")
        try:
            if not is_page and not self.from_this_app():
                return self.reply({"error": "Not allowed"}, status=403)
            if self.command == "GET":
                return self.get(path)
            length = int(self.headers.get("Content-Length") or 0)
            if length > MAX_BODY:
                return self.reply({"error": "That is too large to save."}, status=413)
            body = json.loads(self.rfile.read(length) or b"null")
            return self.change(path, body)
        except storage.Conflict:
            return self.reply({"error": "changed elsewhere"}, status=409)
        except (KeyError, TypeError, ValueError, AttributeError, sqlite3.IntegrityError) as e:
            return self.reply({"error": f"The data isn't in the expected form ({e})."}, status=400)
        except (BrokenPipeError, ConnectionError):
            pass  # the tab was closed
        except Exception as e:
            print("Problem:", repr(e))
            return self.reply({"error": str(e)}, status=500)

    do_GET = do_POST = do_DELETE = handle_request

    def get(self, path):
        if path == "/api/ping":
            return self.reply({"app": "rig-locator"})
        if path == "/saved-data.js":
            with db() as con:
                saved = storage.load_all(con)
            return self.reply(("const SAVED_DATA = " + json.dumps(saved) + ";").encode(), "text/javascript")
        if path == "/api/loading-lists":
            with db() as con:
                return self.reply(storage.loading_lists(con))
        hit = re.fullmatch(r"/api/loading-lists/(\d+)", path)
        if hit:
            with db() as con:
                found = storage.loading_list(con, int(hit[1]))
            return self.reply(found or {"error": "That list is no longer saved."}, status=200 if found else 404)
        name = path.rsplit("/", 1)[-1] or "index.html"  # the page links to ../.js/app.js and so on
        if name in FILES:
            return self.reply(page_file(name), FILES[name])
        return self.reply({"error": "Not found"}, status=404)

    def change(self, path, body):
        hit = re.fullmatch(r"/api/save/(\w+)", path)
        if self.command == "POST" and hit and hit[1] in storage.LISTS:
            if hit[1] in ("wells", "contacts"):
                with LOCK:
                    backup("before new " + hit[1])
            with db() as con:
                return self.reply({"version": storage.save(con, hit[1], body["value"], body["version"])})
        if self.command == "POST" and path == "/api/loading-lists":
            with db() as con:
                return self.reply({"id": storage.save_loading_list(con, body["name"], body["date"], body["rows"])})
        hit = re.fullmatch(r"/api/loading-lists/(\d+)", path)
        if self.command == "DELETE" and hit:
            with db() as con:
                storage.delete_loading_list(con, int(hit[1]))
            return self.reply({})
        return self.reply({"error": "Not found"}, status=404)


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = os.name != "nt"  # on Windows this would let two copies run at once


def already_running():
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(URL + "api/ping", timeout=2) as r:
            return json.load(r).get("app") == "rig-locator"
    except (OSError, ValueError):
        return False


def main():
    if already_running():
        print("The Rig Locator is already running. Opening it in your browser.")
        webbrowser.open(URL)
        return
    try:
        server = Server(("127.0.0.1", PORT), Handler)
    except OSError:
        sys.exit(f"Port {PORT} is used by another program. Close it and try again.")
    prepare_database()
    print(f"The Rig Locator is running at {URL}")
    print("Keep this window open while you work. Close it to stop.")
    print(f"Database: {DB}")
    if "--no-browser" not in sys.argv:
        webbrowser.open(URL)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
