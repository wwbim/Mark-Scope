# -*- coding: utf-8 -*-
"""Capture close-up verification screenshots using shared BrowserSession."""
import asyncio
import base64
import sys
import websockets

from test_common import BrowserSession, HTML_URI, PROJECT_DIR, send_cmd

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")


async def snap():
    with BrowserSession(window_size="1280,850") as session:
        ws_url = session.wait_for_ws_url()
        async with websockets.connect(ws_url, max_size=50 * 1024 * 1024) as ws:
            await send_cmd(ws, 1, "Emulation.setDeviceMetricsOverride", {
                "width": 1280, "height": 850, "deviceScaleFactor": 1, "mobile": False
            })
            await send_cmd(ws, 2, "Page.navigate", {"url": HTML_URI})
            await asyncio.sleep(2.0)
            await send_cmd(ws, 3, "Runtime.evaluate", {
                "expression": "document.getElementById('btn-pin-outline').click()"
            })
            await asyncio.sleep(0.3)

            clips = [
                (4, "slider_dots_perfect.png", {"x": 995, "y": 335, "width": 260, "height": 40, "scale": 3}),
                (5, "title_badge_perfect.png", {"x": 500, "y": 0, "width": 280, "height": 50, "scale": 3}),
                (6, "toolbar_seamless_perfect.png", {"x": 128, "y": 30, "width": 1024, "height": 110, "scale": 1}),
            ]
            for cid, name, clip in clips:
                res = await send_cmd(ws, cid, "Page.captureScreenshot", {"clip": clip})
                if res.get("result", {}).get("data"):
                    (PROJECT_DIR / name).write_bytes(base64.b64decode(res["result"]["data"]))
                    print(f"Saved: {PROJECT_DIR / name}")


if __name__ == "__main__":
    asyncio.run(snap())
