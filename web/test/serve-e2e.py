#!/usr/bin/env python3
"""Local server for the browser end-to-end test (web/test/browser-e2e.html).

  /...              the repository's web/ folder (with web/package/)
  /game/...         the Yume Nikki folder (GAME_SRC)
  /game-list.json   its file list
  POST /log         prints the body
  POST /result/NAME saves the body to OUT_DIR/NAME; "done" ends the server

  OUT_DIR=/tmp/x python3 web/test/serve-e2e.py [port]
"""
import json, os, sys
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

WEB = Path(__file__).resolve().parents[1]
GAME = Path(os.environ.get("GAME_SRC", Path.home() / ".local/share/Steam/steamapps/common/Yume Nikki/yumenikki"))
OUT = Path(os.environ["OUT_DIR"])


class Handler(SimpleHTTPRequestHandler):
    extensions_map = {**SimpleHTTPRequestHandler.extensions_map,
                      ".js": "text/javascript", ".mjs": "text/javascript",
                      ".wasm": "application/wasm", ".json": "application/json"}

    def log_message(self, *args):
        pass

    def translate_path(self, path):
        path = path.split("?", 1)[0]
        if path.startswith("/game/"):
            from urllib.parse import unquote
            return str(GAME / unquote(path[len("/game/"):]))
        return super().translate_path(path)

    def do_GET(self):
        if self.path == "/game-list.json":
            files = sorted(str(p.relative_to(GAME)) for p in GAME.rglob("*") if p.is_file())
            body = json.dumps(files).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        super().do_GET()

    def do_POST(self):
        data = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        if self.path == "/log":
            print(data.decode(), flush=True)
        elif self.path.startswith("/result/"):
            name = self.path[len("/result/"):]
            (OUT / name).write_bytes(data)
            print(f"saved {name} ({len(data)} bytes)", flush=True)
            if name == "done":
                self.server.done = True
        self.send_response(204)
        self.end_headers()


class Server(ThreadingHTTPServer):
    request_queue_size = 128
    daemon_threads = True


server = Server(("127.0.0.1", int(sys.argv[1]) if len(sys.argv) > 1 else 8765),
                partial(Handler, directory=str(WEB)))
server.done = False
import threading
threading.Thread(target=server.serve_forever, daemon=True).start()
import time
while not server.done:
    time.sleep(0.2)
server.shutdown()
