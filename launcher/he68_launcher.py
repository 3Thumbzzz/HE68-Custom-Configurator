"""Desktop launcher for the HE68 configurator.

Serves the bundled docs/ site on a fixed localhost port and opens it in a
dedicated Edge (or Chrome) app window. A Chromium browser is required because
the configurator talks to the keyboard through WebHID. The port is fixed so the
browser keeps saved profiles between launches (storage is tied to the origin).

The launcher also provides a few local JSON endpoints for the web UI:
version info, Caps Lock state, and self-update from GitHub Releases.
"""
from __future__ import annotations

import ctypes
import functools
import http.server
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

APP_NAME = 'HE68 Configurator'
APP_VERSION = '1.1.0'
REPO = '3Thumbzzz/HE68-Custom-Configurator'
ASSET_NAME = 'HE68-Configurator.exe'
RELEASES_API = f'https://api.github.com/repos/{REPO}/releases/latest'
RELEASES_PAGE = f'https://github.com/{REPO}/releases'
USER_AGENT = 'HE68-Configurator-Updater'
PORT = 47268
HOST = '127.0.0.1'
URL = f'http://{HOST}:{PORT}/'
PING_PATH = '/__he68_launcher__'
API_PREFIX = '/__he68__/'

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

# Set by the update endpoint once the new exe is downloaded and the swap
# script is written; the main thread then closes the window and exits.
UPDATE_READY = threading.Event()
UPDATE_SCRIPT: list[Path] = []
_update_lock = threading.Lock()


def site_root() -> Path:
    base = Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parents[1]))
    return base / 'docs'


def is_frozen() -> bool:
    return bool(getattr(sys, 'frozen', False))


def data_dir() -> Path:
    root = Path(os.environ.get('LOCALAPPDATA', Path.home()))
    path = root / 'HE68Configurator'
    path.mkdir(parents=True, exist_ok=True)
    return path


def log(message: str) -> None:
    try:
        with open(data_dir() / 'launcher.log', 'a', encoding='utf-8') as f:
            f.write(f'{time.strftime("%Y-%m-%d %H:%M:%S")} {message}\n')
    except OSError:
        pass


def show_error(message: str) -> None:
    try:
        ctypes.windll.user32.MessageBoxW(None, message, APP_NAME, 0x10)
    except Exception:
        print(message, file=sys.stderr)


def parse_version(text: str) -> tuple[int, ...]:
    nums = re.findall(r'\d+', text or '')
    return tuple(int(n) for n in nums[:3]) + (0,) * (3 - min(3, len(nums)))


def caps_lock_on() -> bool:
    try:
        return bool(ctypes.windll.user32.GetKeyState(0x14) & 1)
    except Exception:
        return False


def fetch_latest_release() -> dict:
    req = urllib.request.Request(RELEASES_API, headers={
        'User-Agent': USER_AGENT,
        'Accept': 'application/vnd.github+json',
    })
    with urllib.request.urlopen(req, timeout=15) as r:
        release = json.load(r)
    tag = release.get('tag_name') or ''
    asset = next((a for a in release.get('assets', []) if a.get('name') == ASSET_NAME), None)
    return {
        'current': APP_VERSION,
        'latest': tag.lstrip('vV'),
        'tag': tag,
        'newer': parse_version(tag) > parse_version(APP_VERSION),
        'notes': (release.get('body') or '')[:4000],
        'page': release.get('html_url') or RELEASES_PAGE,
        'assetUrl': asset and asset.get('browser_download_url'),
        'size': asset and asset.get('size'),
        'frozen': is_frozen(),
    }


def download_update(info: dict) -> Path:
    url, size = info.get('assetUrl'), info.get('size')
    if not url or not size:
        raise RuntimeError(f'The latest release has no {ASSET_NAME} file.')
    folder = data_dir() / 'update'
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / ASSET_NAME
    partial = target.with_suffix('.part')
    req = urllib.request.Request(url, headers={'User-Agent': USER_AGENT})
    with urllib.request.urlopen(req, timeout=60) as r, open(partial, 'wb') as f:
        shutil.copyfileobj(r, f, 1 << 16)
    if partial.stat().st_size != size:
        partial.unlink(missing_ok=True)
        raise RuntimeError('Download was incomplete. Try again.')
    with open(partial, 'rb') as f:
        if f.read(2) != b'MZ':
            partial.unlink(missing_ok=True)
            raise RuntimeError('Downloaded file is not a Windows program.')
    os.replace(partial, target)
    return target


def write_swap_script(new_exe: Path) -> Path:
    """PowerShell script: wait for this process, swap the exe, relaunch."""
    current = Path(sys.executable).resolve()
    old = current.with_name(current.name + '.old')
    script = data_dir() / 'update' / 'apply-update.ps1'

    def q(p: Path) -> str:
        return "'" + str(p).replace("'", "''") + "'"

    # The onefile exe stays locked until both the app and its bootloader
    # parent have exited, so retry the first move until it goes through.
    script.write_text('\n'.join([
        '$ErrorActionPreference = "Stop"',
        f'foreach ($id in {os.getpid()}, {os.getppid()}) {{ try {{ Wait-Process -Id $id -Timeout 30 }} catch {{}} }}',
        '$moved = $false',
        'for ($i = 0; $i -lt 60 -and -not $moved; $i++) {',
        f'  try {{ if (Test-Path {q(old)}) {{ Remove-Item -Force {q(old)} }}',
        f'    Move-Item -Force {q(current)} {q(old)}; $moved = $true }}',
        '  catch { Start-Sleep -Milliseconds 500 }',
        '}',
        'if ($moved) {',
        f'  try {{ Move-Item -Force {q(new_exe)} {q(current)} }}',
        f'  catch {{ Move-Item -Force {q(old)} {q(current)} }}',
        '}',
        f'Start-Process -FilePath {q(current)}',
        '',
    ]), encoding='utf-8')
    return script


def run_swap_script(script: Path) -> None:
    """Start the swap script so it outlives this process.

    The PyInstaller bootloader may hold the app in a job object that kills
    child processes on exit, so the script must escape the job: first by
    breaking away, otherwise by having WMI start it (WMI children aren't ours).
    Don't use DETACHED_PROCESS: Windows PowerShell exits without running then.
    """
    command = ['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass',
               '-WindowStyle', 'Hidden', '-File', str(script)]
    no_window, new_group, breakaway = 0x08000000, 0x00000200, 0x01000000
    # The relaunched exe must not inherit this instance's PyInstaller state,
    # or it tries to load Python from our (deleted) temp folder.
    env = {k: v for k, v in os.environ.items()
           if not k.upper().startswith(('_PYI', '_MEIPASS'))}
    env['PYINSTALLER_RESET_ENVIRONMENT'] = '1'
    try:
        proc = subprocess.Popen(command, creationflags=no_window | new_group | breakaway,
                                close_fds=True, cwd=tempfile.gettempdir(), env=env)
        log(f'update script started with breakaway (pid {proc.pid})')
        return
    except OSError as exc:
        log(f'breakaway refused ({exc}); starting update script through WMI')
    line = subprocess.list2cmdline(command).replace("'", "''")
    subprocess.run([
        'powershell.exe', '-NoProfile', '-Command',
        "Invoke-CimMethod -ClassName Win32_Process -MethodName Create "
        f"-Arguments @{{CommandLine='{line}'}} | Out-Null",
    ], creationflags=no_window, timeout=30, check=False)


def cleanup_old_exe() -> None:
    if not is_frozen():
        return
    old = Path(sys.executable).resolve()
    old = old.with_name(old.name + '.old')
    try:
        old.unlink(missing_ok=True)
    except OSError:
        pass


class Handler(http.server.SimpleHTTPRequestHandler):
    # Windows registry MIME mappings can be wrong (e.g. .js as text/plain),
    # which breaks module scripts, so use a fixed table.
    extensions_map = {**http.server.SimpleHTTPRequestHandler.extensions_map, **MIME}

    def send_json(self, data: dict, status: int = 200) -> None:
        body = json.dumps(data).encode()
        self.send_response(status)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def local_request(self) -> bool:
        # Only accept same-origin calls from the app itself.
        origin = self.headers.get('Origin')
        return origin in (None, URL.rstrip('/'))

    def do_GET(self):
        if self.path == PING_PATH:
            body = b'he68'
            self.send_response(200)
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if self.path.startswith(API_PREFIX):
            if not self.local_request():
                return self.send_json({'error': 'forbidden'}, 403)
            route = self.path[len(API_PREFIX):].split('?')[0]
            if route == 'version':
                return self.send_json({'version': APP_VERSION, 'frozen': is_frozen(),
                                       'releases': RELEASES_PAGE})
            if route == 'caps':
                return self.send_json({'caps': caps_lock_on()})
            if route == 'update/check':
                try:
                    return self.send_json(fetch_latest_release())
                except Exception as exc:
                    return self.send_json({'error': f'Could not reach GitHub: {exc}'}, 502)
            return self.send_json({'error': 'not found'}, 404)
        super().do_GET()

    def do_POST(self):
        if self.path.split('?')[0] != API_PREFIX + 'update/apply':
            return self.send_json({'error': 'not found'}, 404)
        if not self.local_request():
            return self.send_json({'error': 'forbidden'}, 403)
        if not is_frozen():
            return self.send_json({'error': 'Self-update only works in the packaged exe.'}, 400)
        if not _update_lock.acquire(blocking=False):
            return self.send_json({'error': 'An update is already in progress.'}, 409)
        try:
            info = fetch_latest_release()
            if not info['newer']:
                return self.send_json({'error': 'You already have the latest version.'}, 400)
            new_exe = download_update(info)
            UPDATE_SCRIPT[:] = [write_swap_script(new_exe)]
            self.send_json({'ok': True, 'version': info['latest']})
            UPDATE_READY.set()
        except Exception as exc:
            self.send_json({'error': str(exc)}, 500)
        finally:
            _update_lock.release()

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
    path = data_dir() / 'browser-profile'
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
        # Keep Functional lighting responsive while minimized or behind other windows.
        '--disable-background-timer-throttling',
        '--disable-renderer-backgrounding',
        '--disable-backgrounding-occluded-windows',
    ])


def main() -> int:
    cleanup_old_exe()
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
    window = open_window(browser)
    while window.poll() is None and not UPDATE_READY.wait(0.5):
        pass

    if UPDATE_READY.is_set():
        log('update ready; closing window')
        try:
            run_swap_script(UPDATE_SCRIPT[0])
        except Exception as exc:
            log(f'could not start update script: {exc!r}')
        window.terminate()
        try:
            window.wait(10)
        except subprocess.TimeoutExpired:
            window.kill()
        server.shutdown()
        log('launcher exiting for update')
        return 0

    server.shutdown()
    return 0


if __name__ == '__main__':
    sys.exit(main())
