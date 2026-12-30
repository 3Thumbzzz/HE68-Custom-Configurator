"""Desktop launcher for the HE68 configurator.

Serves the bundled docs/ site on a fixed localhost port and opens it in a
dedicated Edge (or Chrome) app window. A Chromium browser is required because
the configurator talks to the keyboard through WebHID. The port is fixed so the
browser keeps saved profiles between launches (storage is tied to the origin).
"""
from __future__ import annotations

import ctypes
import functools
import http.server
import os
import shutil
import socket
import subprocess
import sys
import threading
import urllib.request
from pathlib import Path

APP_NAME = 'HE68 Configurator'
PORT = 47268
HOST = '127.0.0.1'
URL = f'http://{HOST}:{PORT}/'
PING_PATH = '/__he68_launcher__'

MIME = {
    '.html': 'text/html; charset=utf-8',
    '.js': 'text/javascript; charset=utf-8',
    '.mjs': 'text/javascript; charset=utf-8',
    '.css': 'text/css; charset=utf-8',
    '.json': 'application/json',
    '.wasm': 'application/wasm',
    '.svg': 'image/svg+xml',
    '.png': 'image/png',
    '.jpg': 'image/jpeg',
    '.gif': 'image/gif',
    '.webp': 'image/webp',
    '.ico': 'image/x-icon',
    '.woff': 'font/woff',
    '.woff2': 'font/woff2',
    '.ttf': 'font/ttf',
}


def site_root() -> Path:
    base = Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parents[1]))
    return base / 'docs'


def show_error(message: str) -> None:
    try:
        ctypes.windll.user32.MessageBoxW(None, message, APP_NAME, 0x10)
    except Exception:
        print(message, file=sys.stderr)


class Handler(http.server.SimpleHTTPRequestHandler):
    # Windows registry MIME mappings can be wrong (e.g. .js as text/plain),
    # which breaks module scripts, so use a fixed table.
    extensions_map = {**http.server.SimpleHTTPRequestHandler.extensions_map, **MIME}

    def do_GET(self):
        if self.path == PING_PATH:
            body = b'he68'
            self.send_response(200)
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        super().do_GET()

    def end_headers(self):
        self.send_header('Cache-Control', 'no-cache')
        super().end_headers()

    def log_message(self, *args):
        pass


def already_running() -> bool:
    try:
        with urllib.request.urlopen(URL.rstrip('/') + PING_PATH, timeout=1) as r:
            return r.read() == b'he68'
    except Exception:
        return False


def find_browser() -> str | None:
    candidates = []
    for env in ('PROGRAMFILES(X86)', 'PROGRAMFILES', 'LOCALAPPDATA'):
        root = os.environ.get(env)
        if not root:
            continue
        candidates += [
            Path(root, 'Microsoft', 'Edge', 'Application', 'msedge.exe'),
            Path(root, 'Google', 'Chrome', 'Application', 'chrome.exe'),
            Path(root, 'BraveSoftware', 'Brave-Browser', 'Application', 'brave.exe'),
        ]
    for path in candidates:
        if path.is_file():
            return str(path)
    for name in ('msedge', 'chrome'):
        found = shutil.which(name)
        if found:
            return found
    return None


def profile_dir() -> Path:
    root = Path(os.environ.get('LOCALAPPDATA', Path.home()))
    path = root / 'HE68Configurator' / 'browser-profile'
    path.mkdir(parents=True, exist_ok=True)
    return path


def open_window(browser: str) -> subprocess.Popen:
    return subprocess.Popen([
        browser,
        f'--app={URL}',
        f'--user-data-dir={profile_dir()}',
        '--no-first-run',
        '--no-default-browser-check',
        '--window-size=1400,900',
    ])


def main() -> int:
    browser = find_browser()
    if not browser:
        show_error('Microsoft Edge or Google Chrome is required (WebHID support).')
        return 1

    if already_running():
        open_window(browser)
        return 0

    root = site_root()
    if not (root / 'index.html').is_file():
        show_error(f'Bundled site not found at {root}')
        return 1

    handler = functools.partial(Handler, directory=str(root))
    try:
        server = http.server.ThreadingHTTPServer((HOST, PORT), handler)
    except OSError:
        show_error(f'Port {PORT} is in use by another program, so the configurator cannot start.')
        return 1
    threading.Thread(target=server.serve_forever, daemon=True).start()

    # With a dedicated profile this process is the browser itself and lives
    # until the last window closes, at which point the server stops too.
    open_window(browser).wait()
    server.shutdown()
    return 0


if __name__ == '__main__':
    sys.exit(main())
