# -*- coding: utf-8 -*-
"""
Automated verification for Mark Scope PWA support (root & Deliverables manifests, SW, file://).
"""
import asyncio
import http.server
import json
import sys
import threading
import time
import urllib.request
import websockets

from test_common import (
    BrowserSession,
    HTML_URI,
    ROOT_DIR,
    ReusableTCPServer,
    find_free_port,
    get_eval_value,
    send_cmd,
)

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")


class SilentHTTPHandler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT_DIR), **kwargs)

    def log_message(self, format, *args):
        pass


async def verify_pwa():
    # 1. Verify both root and Deliverables manifests
    for rel, expected_action in [
        ("manifest.json", "./Deliverables/MarkScope.html"),
        ("Deliverables/manifest.json", "./MarkScope.html"),
    ]:
        manifest = json.loads((ROOT_DIR / rel).read_text(encoding="utf-8"))
        assert manifest.get("display") == "standalone"
        assert manifest.get("start_url")
        assert len(manifest.get("icons", [])) >= 2
        assert manifest["file_handlers"][0]["action"] == expected_action
    print("[Check 1] Root & Deliverables manifest.json verified!")

    # 2. Start reusable local HTTP server on free port
    http_port = find_free_port()
    httpd = ReusableTCPServer(("127.0.0.1", http_port), SilentHTTPHandler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    time.sleep(0.3)

    try:
        for path in (
            "/manifest.json",
            "/sw.js",
            "/Deliverables/manifest.json",
            "/Deliverables/sw.js",
            "/assets/icons/icon-192.png",
            "/Deliverables/assets/icons/favicon.png",
        ):
            with urllib.request.urlopen(f"http://127.0.0.1:{http_port}{path}", timeout=5) as resp:
                assert resp.status == 200, f"{path} returned {resp.status}"
        print("[Check 2] All root & Deliverables PWA endpoints returned HTTP 200 OK!")

        with BrowserSession(window_size="1280,850", start_url=f"http://127.0.0.1:{http_port}/index.html") as session:
            ws_url = session.wait_for_ws_url()
            async with websockets.connect(ws_url, max_size=50 * 1024 * 1024) as ws:
                mid = 1
                await send_cmd(ws, mid, "Page.enable"); mid += 1
                await send_cmd(ws, mid, "Runtime.enable"); mid += 1
                await send_cmd(ws, mid, "Page.navigate", {"url": f"http://127.0.0.1:{http_port}/index.html"}); mid += 1
                await asyncio.sleep(2.4)

                res_manifest = await send_cmd(ws, mid, "Runtime.evaluate", {
                    "expression": """
                    (() => ({
                        hasManifestLink: !!document.querySelector('link[rel="manifest"]'),
                        themeColor: document.querySelector('meta[name="theme-color"]')?.content || null,
                        hasMarkScopeApp: !!window.markScopeApp
                    }))()
                    """,
                    "returnByValue": True,
                }); mid += 1
                mi = get_eval_value(res_manifest, {})
                print(f"[Check 3] {mi}")
                assert mi.get("hasManifestLink") is True and mi.get("hasMarkScopeApp") is True

                res_sw = await send_cmd(ws, mid, "Runtime.evaluate", {
                    "expression": """
                    (async () => {
                        if (!('serviceWorker' in navigator)) return { supported: false };
                        const regs = await navigator.serviceWorker.getRegistrations();
                        return { supported: true, count: regs.length };
                    })()
                    """,
                    "awaitPromise": True,
                    "returnByValue": True,
                }); mid += 1
                sw_info = get_eval_value(res_sw, {})
                print(f"[Check 4] {sw_info}")
                assert sw_info.get("supported") is True and sw_info.get("count", 0) >= 1

                # Local file:// check
                await send_cmd(ws, mid, "Page.navigate", {"url": HTML_URI}); mid += 1
                await asyncio.sleep(2.0)
                res_file = await send_cmd(ws, mid, "Runtime.evaluate", {
                    "expression": """
                    (() => ({
                        protocol: window.location.protocol,
                        hasApp: !!window.markScopeApp,
                        editorRendered: !!document.querySelector('.vditor-reset')
                    }))()
                    """,
                    "returnByValue": True,
                })
                fi = get_eval_value(res_file, {})
                print(f"[Check 5] {fi}")
                assert fi.get("protocol") == "file:" and fi.get("hasApp") and fi.get("editorRendered")

        print("[PASS] All PWA & standalone checks passed!")
        return True
    finally:
        httpd.shutdown()
        httpd.server_close()


if __name__ == "__main__":
    asyncio.run(verify_pwa())
