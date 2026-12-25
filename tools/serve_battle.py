#!/usr/bin/env python3
"""serve_battle.py — mini-server die battle.html als-root serveert.

De bestandsviewer in de workspace toont HTML als broncode, niet als gerenderde
pagina. Deze server laat een eigen preview-kachel ontstaan die direct de
draaiende demo opent:

  GET /            -> battle.html
  GET /<pad>       -> bestand uit de repository-wortel (sprites, manifest.json)

Antwoorden krijgen no-cache headers, zodat nieuwe sprites of een aangepaste
manifest meteen zichtbaar zijn zonder handmatig reloaden.

  python3 tools/serve_battle.py [poort]      (standaard 8080)
"""
import os
import sys
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGE = os.path.join(ROOT, "battle.html")
PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8080


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=ROOT, **kw)

    def end_headers(self):
        self.send_header("Cache-Control", "no-store, must-revalidate")
        super().end_headers()

    def do_GET(self):
        path = self.path.split("?", 1)[0].split("#", 1)[0]
        if path in ("/", "/battle", "/battle.html"):
            with open(PAGE, "rb") as fh:
                data = fh.read()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        super().do_GET()

    def log_message(self, fmt, *args):
        return


if __name__ == "__main__":
    srv = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    print("battle-demo draait op http://0.0.0.0:%d/" % PORT, flush=True)
    srv.serve_forever()
