# -*- coding: utf-8 -*-
"""
Automated verification for floating outline:
1. Collapsed dashes showing top 2 levels (level-top & level-sub)
2. Outline default depth set to H3
3. Top header '大纲' button removed
4. Active dash highlight updating on page scroll (and surviving mode switch)
5. Editor focus-within background darkening to #050811 (rgb(5, 8, 17))
"""
import asyncio
import base64
import sys
import websockets

from test_common import BrowserSession, HTML_URI, PROJECT_DIR, get_eval_value, send_cmd

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")


async def verify():
    with BrowserSession(window_size="1280,850") as session:
        ws_url = session.wait_for_ws_url()
        async with websockets.connect(ws_url, max_size=50 * 1024 * 1024) as ws:
            msg_id = 1
            await send_cmd(ws, msg_id, "Page.enable"); msg_id += 1
            await send_cmd(ws, msg_id, "Runtime.enable"); msg_id += 1
            await send_cmd(ws, msg_id, "Page.navigate", {"url": HTML_URI}); msg_id += 1
            await asyncio.sleep(2.2)

            res1 = await send_cmd(ws, msg_id, "Runtime.evaluate", {
                "expression": "document.getElementById('btn-toggle-outline') !== null",
                "returnByValue": True,
            }); msg_id += 1
            assert get_eval_value(res1) is False

            res2 = await send_cmd(ws, msg_id, "Runtime.evaluate", {
                "expression": """
                (() => {
                    const dashes = Array.from(document.querySelectorAll('.ms-dash'));
                    return {
                        totalDashes: dashes.length,
                        topDashesCount: dashes.filter(d => d.classList.contains('level-top')).length,
                        subDashesCount: dashes.filter(d => d.classList.contains('level-sub')).length,
                        activeDashesCount: dashes.filter(d => d.classList.contains('active')).length
                    };
                })()
                """,
                "returnByValue": True,
            }); msg_id += 1
            v2 = get_eval_value(res2, {})
            print(f"[Check 2] {v2}")
            assert v2.get("totalDashes", 0) >= 2 and v2.get("topDashesCount", 0) >= 1
            assert v2.get("subDashesCount", 0) >= 1 and v2.get("activeDashesCount") == 1

            snap1 = await send_cmd(ws, msg_id, "Page.captureScreenshot", {"format": "png"}); msg_id += 1
            if snap1.get("result", {}).get("data"):
                (PROJECT_DIR / "dashes_2level_verified.png").write_bytes(base64.b64decode(snap1["result"]["data"]))

            res3 = await send_cmd(ws, msg_id, "Runtime.evaluate", {
                "expression": """
                (() => {
                    document.getElementById('btn-pin-outline').click();
                    const activeDots = Array.from(document.querySelectorAll('.level-dot.active'));
                    const dotLevels = activeDots.map(d => parseInt(d.getAttribute('data-level'), 10));
                    const items = Array.from(document.querySelectorAll('.float-outline-item'));
                    const visible = items.filter(i => i.style.display !== 'none');
                    return {
                        activeDotCount: activeDots.length,
                        maxActiveLevel: Math.max(...dotLevels),
                        visibleLevels: visible.map(i => i.getAttribute('data-level'))
                    };
                })()
                """,
                "returnByValue": True,
            }); msg_id += 1
            v3 = get_eval_value(res3, {})
            print(f"[Check 3] {v3}")
            assert v3.get("maxActiveLevel") == 3 and v3.get("activeDotCount") == 3
            assert all(int(lvl) <= 3 for lvl in v3.get("visibleLevels", []))

            await send_cmd(ws, msg_id, "Runtime.evaluate", {
                "expression": "document.getElementById('btn-pin-outline').click()"
            }); msg_id += 1
            await asyncio.sleep(0.25)

            res4 = await send_cmd(ws, msg_id, "Runtime.evaluate", {
                "expression": """
                (() => {
                    const h2 = document.querySelector('h2');
                    h2.scrollIntoView({ behavior: 'instant', block: 'start' });
                    window.markScopeApp.outline.updateActiveHeadingOnScroll();
                    const dashes = Array.from(document.querySelectorAll('.ms-dash'));
                    return { activeDashIndex: dashes.indexOf(document.querySelector('.ms-dash.active')) };
                })()
                """,
                "returnByValue": True,
            }); msg_id += 1
            v4 = get_eval_value(res4, {})
            print(f"[Check 4] {v4}")
            assert v4.get("activeDashIndex", 0) > 0

            res5 = await send_cmd(ws, msg_id, "Runtime.evaluate", {
                "expression": """
                (async () => {
                    const viewport = document.querySelector('.editor-viewport');
                    const editorArea = document.querySelector('.vditor-ir .vditor-reset') || document.querySelector('.vditor-reset');
                    window.markScopeApp.vditor.focus();
                    if (editorArea) editorArea.focus();
                    await new Promise(r => setTimeout(r, 380));
                    const focusedBg = window.getComputedStyle(viewport).backgroundColor;
                    const resetBg = window.getComputedStyle(editorArea).backgroundColor;
                    return { focusedBg, resetBg, isDarkened: focusedBg === 'rgb(5, 8, 17)' || resetBg === 'rgb(5, 8, 17)' };
                })()
                """,
                "awaitPromise": True,
                "returnByValue": True,
            }); msg_id += 1
            v5 = get_eval_value(res5, {})
            print(f"[Check 5] {v5}")
            assert v5.get("isDarkened") is True

            snap2 = await send_cmd(ws, msg_id, "Page.captureScreenshot", {"format": "png"})
            if snap2.get("result", {}).get("data"):
                (PROJECT_DIR / "editor_focus_darkened_verified.png").write_bytes(base64.b64decode(snap2["result"]["data"]))

            print("[PASS] Floating outline tests all passed!")
            return True


if __name__ == "__main__":
    asyncio.run(verify())
