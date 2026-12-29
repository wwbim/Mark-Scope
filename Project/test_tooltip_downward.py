# -*- coding: utf-8 -*-
"""Verify downward rendering of Vditor floating toolbar tooltips."""
import asyncio
import base64
import sys
import websockets

from test_common import BrowserSession, HTML_URI, PROJECT_DIR, get_eval_value, send_cmd

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")


async def test_tooltip():
    with BrowserSession(window_size="1280,850") as session:
        ws_url = session.wait_for_ws_url()
        async with websockets.connect(ws_url, max_size=50 * 1024 * 1024) as ws:
            mid = 1
            await send_cmd(ws, mid, "Emulation.setDeviceMetricsOverride", {
                "width": 1280, "height": 850, "deviceScaleFactor": 1, "mobile": False
            }); mid += 1
            await send_cmd(ws, mid, "Page.navigate", {"url": HTML_URI}); mid += 1
            await asyncio.sleep(2.0)

            res = await send_cmd(ws, mid, "Runtime.evaluate", {
                "expression": """
                (() => {
                    const btn = document.querySelector('.vditor-toolbar [data-type="bold"] button') || document.querySelector('.vditor-toolbar .vditor-tooltipped');
                    btn.classList.add('vditor-tooltipped--hover');
                    const s = window.getComputedStyle(btn, '::after');
                    const r = btn.getBoundingClientRect();
                    return { ariaLabel: btn.getAttribute('aria-label'), top: s.top, marginTop: s.marginTop, btnHeight: r.height };
                })()
                """,
                "returnByValue": True,
            }); mid += 1
            print("Tooltip info:", get_eval_value(res, {}))

            snap = await send_cmd(ws, mid, "Page.captureScreenshot", {
                "clip": {"x": 380, "y": 45, "width": 400, "height": 110, "scale": 2}
            })
            if snap.get("result", {}).get("data"):
                out = PROJECT_DIR / "toolbar_tooltip_downward.png"
                out.write_bytes(base64.b64decode(snap["result"]["data"]))
                print(f"Saved: {out}")


if __name__ == "__main__":
    asyncio.run(test_tooltip())
