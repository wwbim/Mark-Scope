# -*- coding: utf-8 -*-
"""
Shared CDP & headless browser helpers for Mark Scope test/inspection scripts.
- Auto-detects Edge/Chrome across Windows, macOS, and Linux (or MARKSCOPE_BROWSER)
- Allocates free ephemeral ports (avoids port collisions)
- Enforces asyncio timeouts on all CDP WebSocket reads
- Always terminates browser process and removes temporary profile directory
- Never passes --disable-web-security
"""
import asyncio
import json
import os
import pathlib
import shutil
import socket
import socketserver
import subprocess
import tempfile
import time
import urllib.request

PROJECT_DIR = pathlib.Path(__file__).resolve().parent
ROOT_DIR = PROJECT_DIR.parent
HTML_PATH = ROOT_DIR / "Deliverables" / "MarkScope.html"
HTML_URI = HTML_PATH.as_uri()


def find_browser_executable():
    env_browser = os.environ.get("MARKSCOPE_BROWSER")
    if env_browser and os.path.exists(env_browser):
        return env_browser

    candidates = [
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        "/usr/bin/microsoft-edge",
        "/usr/bin/google-chrome",
        "/usr/bin/chromium",
        "/usr/bin/chromium-browser",
    ]
    for path in candidates:
        if os.path.exists(path):
            return path

    for name in ("msedge", "microsoft-edge", "google-chrome", "chrome", "chromium"):
        found = shutil.which(name)
        if found:
            return found

    raise FileNotFoundError(
        "No Edge/Chrome executable found. Set MARKSCOPE_BROWSER to a valid browser binary."
    )


def find_free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class ReusableTCPServer(socketserver.TCPServer):
    allow_reuse_address = True


class BrowserSession:
    """Context manager managing a headless browser process and isolated temp profile."""

    def __init__(self, window_size="1280,850", start_url="about:blank", extra_args=None):
        self.window_size = window_size
        self.start_url = start_url
        self.extra_args = list(extra_args or [])
        self.port = find_free_port()
        self.temp_profile = None
        self.proc = None

    def __enter__(self):
        browser = find_browser_executable()
        self.temp_profile = tempfile.mkdtemp(prefix="markscope_cdp_")
        cmd = [
            browser,
            "--headless=new",
            f"--remote-debugging-port={self.port}",
            f"--user-data-dir={self.temp_profile}",
            "--disable-gpu",
            "--no-sandbox",
            f"--window-size={self.window_size}",
            *self.extra_args,
            self.start_url,
        ]
        self.proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return self

    def wait_for_ws_url(self, timeout=12.0):
        deadline = time.time() + timeout
        while time.time() < deadline:
            if self.proc.poll() is not None:
                raise RuntimeError(f"Browser exited prematurely with code {self.proc.returncode}")
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/json", timeout=2) as resp:
                    targets = json.loads(resp.read().decode("utf-8"))
                pages = [t for t in targets if t.get("type") == "page" and t.get("webSocketDebuggerUrl")]
                if pages:
                    return pages[0]["webSocketDebuggerUrl"]
            except Exception:
                time.sleep(0.25)
        raise TimeoutError(f"Timed out waiting for CDP endpoint on port {self.port}")

    def __exit__(self, exc_type, exc, tb):
        if self.proc is not None:
            try:
                self.proc.kill()
                self.proc.wait(timeout=5)
            except Exception:
                pass
        if self.temp_profile:
            shutil.rmtree(self.temp_profile, ignore_errors=True)
        return False


async def send_cmd(ws, msg_id, method, params=None, timeout=15.0):
    payload = {"id": msg_id, "method": method}
    if params is not None:
        payload["params"] = params
    await ws.send(json.dumps(payload))
    deadline = asyncio.get_running_loop().time() + timeout
    while True:
        remaining = deadline - asyncio.get_running_loop().time()
        if remaining <= 0:
            raise TimeoutError(f"Timed out waiting for CDP response id={msg_id} ({method})")
        resp = await asyncio.wait_for(ws.recv(), timeout=remaining)
        data = json.loads(resp)
        if data.get("id") == msg_id:
            return data


def get_eval_value(res, default=None):
    r = res.get("result", {})
    if "result" in r and "value" in r["result"]:
        return r["result"]["value"]
    return r.get("value", default)
