"""Serve only the proof and compiled binaries, never the lab or its recordings."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUT = ROOT.parent / 'private/wasm32/bin'
ROUTES = {'/': ROOT / 'index.html', '/worker.js': ROOT / 'worker.js', '/page.js': ROOT / 'page.js',
          '/controller.wasm': ROOT.parent / 'private/controller.wasm',
          '/audiocpp_cli.js': OUT / 'audiocpp_cli.js', '/audiocpp_cli.wasm': OUT / 'audiocpp_cli.wasm'}


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        path = ROUTES.get(self.path)
        if self.headers.get('Host') != '127.0.0.1:8163' or not path or not path.is_file():
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header('Cross-Origin-Opener-Policy', 'same-origin')
        self.send_header('Cross-Origin-Embedder-Policy', 'require-corp')
        self.send_header('Cross-Origin-Resource-Policy', 'same-origin')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Security-Policy', "default-src 'none'; script-src 'self' 'wasm-unsafe-eval'; worker-src 'self' blob:; connect-src 'self'; media-src blob:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
        self.send_header('Content-Type', {'.wasm': 'application/wasm', '.js': 'text/javascript', '.html': 'text/html; charset=utf-8'}[path.suffix])
        self.send_header('Content-Length', str(path.stat().st_size))
        self.end_headers()
        self.wfile.write(path.read_bytes())

    def log_message(self, *args):
        pass


if __name__ == '__main__':
    ThreadingHTTPServer(('127.0.0.1', 8163), Handler).serve_forever()
