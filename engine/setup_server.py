#!/usr/bin/env python3
"""setup_server.py - the first start: a page that asks for the firmware update and the key, on the port the console will use.

It ends (exit code 0) when the console is ready to be switched on; run.sh then starts bridge/rx3_web.py on the same port and the
page, which keeps asking /api/status, shows the console.

  GET  /                      the page (bridge/setup.html)
  GET  /api/status            {"setup": true, "update": {...}|null, "key": bool, "step", "part", "error"}
  POST /api/setup/update      the file as it is, XDJRX3.UPD or its .zip
  POST /api/setup/key         the key file as it is
  POST /api/setup/start       prepares the console
  POST /api/stop              gives up (exit code 1)
"""
import argparse, json, os, shutil, sys, threading, time
from http.server import BaseHTTPRequestHandler

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "../bridge")]
import provision                                    # noqa: E402
from server import LOCAL_HOSTS, make_server         # noqa: E402

PAGES = {"/": ("setup.html", "text/html; charset=utf-8"), "/i18n.js": ("i18n.js", "text/javascript; charset=utf-8"),
         "/icon.svg": ("icon.svg", "image/svg+xml"), "/manifest.webmanifest": ("manifest.webmanifest", "application/manifest+json")}
MAX_UPDATE = 512 << 20


class Setup:
    def __init__(self, data, lib):
        self.data, self.lib, self.lock = data, lib, threading.Lock()
        self.file = os.path.join(data, "update.tmp")
        self.update, self.key, self.step, self.part, self.error, self.done = None, None, "", 0, None, threading.Event()

    def status(self):
        return {"setup": True, "update": self.update, "key": self.key is not None, "step": self.step, "part": round(self.part, 3), "error": self.error}

    def take_update(self, stream, size, name):
        if not 0 < size <= MAX_UPDATE:
            raise provision.SetupError("not-rx3")
        with self.lock:
            self.update = self.error = None
            with open(self.file, "wb") as f:
                while size:
                    piece = stream.read(min(size, 1 << 20))
                    if not piece:
                        raise provision.SetupError("damaged", "the upload stopped")
                    f.write(piece)
                    size -= len(piece)
            version = provision.check_update(provision.read_update(self.file))
            if version not in provision.PLAYERS.values():
                raise provision.SetupError("version", version)
            self.update = {"name": name[:120], "version": version}

    def take_key(self, data):
        provision.read_key(data)
        self.key, self.error = data, None

    def start(self):
        with self.lock:
            if self.step or self.update is None or self.key is None:
                return False
            self.step, self.part, self.error = "read", 0, None
        threading.Thread(target=self._work, daemon=True).start()
        return True

    def _progress(self, step, part):
        self.step, self.part = step, part

    def _work(self):
        try:
            provision.provision(self.file, self.key, self.data, self.lib, self._progress)
            os.unlink(self.file)
            self.step = "done"
            self.done.set()
        except provision.SetupError as e:
            print(f"setup: {e.code}: {e}", flush=True)
            self.step, self.error = "", {"code": e.code, "text": str(e)}
            if e.code in ("wrong-key", "bad-key"):
                self.key = None
            else:
                self.update = None
        except Exception as e:                      # disk full, a file that is not what it seems…: the page says so and one can try again
            print(f"setup: {e!r}", flush=True)
            self.step, self.error = "", {"code": "space" if getattr(e, "errno", 0) == 28 else "other", "text": str(e)}


class Body:
    """The body of a request. It is always read to the end, and the connection left open: closed right after an answer, WSL loses the answer."""
    def __init__(self, stream, size):
        self.stream, self.left = stream, size

    def read(self, n):
        piece = self.stream.read(min(n, self.left))
        self.left -= len(piece)
        return piece

    def drain(self):
        while self.left and self.read(1 << 20):
            pass


def make_handler(setup, pages):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *_):
            pass

        def _send(self, code, body, ctype="application/json"):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Cross-Origin-Opener-Policy", "same-origin")          # as the console's page, which comes after this one
            self.send_header("Cross-Origin-Embedder-Policy", "require-corp")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, obj, code=200):
            self._send(code, json.dumps(obj).encode())

        def _trusted(self):
            """Only the page served from here: another site open in the browser must not get in."""
            host, origin = self.headers.get("Host") or "", self.headers.get("Origin")
            if host.rsplit(":", 1)[0] in LOCAL_HOSTS and origin in (None, f"http://{host}"):
                return True
            Body(self.rfile, int(self.headers.get("Content-Length") or 0)).drain()
            self._send(403, b"not allowed", "text/plain")
            return False

        def do_GET(self):
            path = self.path.split("?", 1)[0]
            if not self._trusted():
                return
            if path == "/api/status":
                return self._json(setup.status())
            if path not in PAGES:
                return self._send(404, b"not found", "text/plain")
            with open(os.path.join(pages, PAGES[path][0]), "rb") as f:
                self._send(200, f.read(), PAGES[path][1])

        def do_POST(self):
            path = self.path.split("?", 1)[0]
            if not self._trusted():
                return
            size = int(self.headers.get("Content-Length") or 0)
            body = Body(self.rfile, size)
            try:
                if path == "/api/setup/update":
                    setup.take_update(body, size, self.headers.get("X-Name") or "")
                elif path == "/api/setup/key" and size <= 4096:
                    setup.take_key(body.read(size))
                elif path == "/api/stop":
                    body.drain()
                    self._json({"ok": True})
                    os._exit(1)
                elif path == "/api/setup/start":
                    body.drain()
                    return self._json({"ok": setup.start()})
                else:
                    body.drain()
                    return self._json({"ok": False, "error": {"code": "bad-key", "text": ""}}, 400)
                self._json({"ok": True, "status": setup.status()})
            except provision.SetupError as e:
                body.drain()
                self._json({"ok": False, "error": {"code": e.code, "text": str(e)}}, 400)
            except OSError as e:
                body.drain()
                self._json({"ok": False, "error": {"code": "space" if e.errno == 28 else "other", "text": str(e)}}, 500)
    return Handler


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--data", default="/data")
    ap.add_argument("--lib", default="/opt/rx3/lib")
    ap.add_argument("--pages", default=os.path.join(HERE, "../bridge"))
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=4480)
    a = ap.parse_args()
    shutil.rmtree(os.path.join(a.data, "console.new"), ignore_errors=True)
    setup = Setup(a.data, a.lib)
    srv = make_server(a.host, a.port, make_handler(setup, a.pages))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    print(f"setup page ready: http://localhost:{a.port}", flush=True)
    setup.done.wait()
    time.sleep(1)                                   # the page reads that it is done
    srv.shutdown()


if __name__ == "__main__":
    main()
