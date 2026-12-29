# -*- coding: utf-8 -*-
"""
Automated verification for floating toolbar, window-centered title,
880px reader mode, outline dash blur feathering, and right alignment.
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
            await send_cmd(ws, msg_id, "Emulation.setDeviceMetricsOverride", {
                "width": 1280, "height": 850, "deviceScaleFactor": 1, "mobile": False
            }); msg_id += 1
            await send_cmd(ws, msg_id, "Page.navigate", {"url": HTML_URI}); msg_id += 1
            await asyncio.sleep(2.2)

            res1 = await send_cmd(ws, msg_id, "Runtime.evaluate", {
                "expression": """
                (() => {
                    const toolbar = document.querySelector('.vditor-toolbar');
                    const modeSwitch = toolbar?.querySelector('.mode-switch-group');
                    const divider = toolbar?.querySelector('.mode-toolbar-divider');
                    const rect = toolbar.getBoundingClientRect();
                    return {
                        hasToolbar: !!toolbar,
                        hasModeSwitch: !!modeSwitch,
                        hasDivider: !!divider,
                        isFirstChild: toolbar.firstElementChild === modeSwitch,
                        toolbarCenterDiff: Math.abs((rect.left + rect.right) / 2 - window.innerWidth / 2),
                    };
                })()
                """,
                "returnByValue": True,
            }); msg_id += 1
            v1 = get_eval_value(res1, {})
            print(f"[Check 1] {v1}")
            assert v1.get("hasToolbar") and v1.get("hasModeSwitch") and v1.get("hasDivider")
            assert v1.get("isFirstChild") and v1.get("toolbarCenterDiff", 999) < 15

            res2 = await send_cmd(ws, msg_id, "Runtime.evaluate", {
                "expression": """
                (() => {
                    const rect = document.querySelector('.file-title-wrapper').getBoundingClientRect();
                    const diff = Math.abs((rect.left + rect.right) / 2 - window.innerWidth / 2);
                    return { diff, isCentered: diff <= 2 };
                })()
                """,
                "returnByValue": True,
            }); msg_id += 1
            v2 = get_eval_value(res2, {})
            print(f"[Check 2] {v2}")
            assert v2.get("isCentered") is True

            res3 = await send_cmd(ws, msg_id, "Runtime.evaluate", {
                "expression": """
                (async () => {
                    window.markScopeApp.enterReaderMode();
                    await new Promise(r => setTimeout(r, 200));
                    const resetEl = document.querySelector('.vditor-ir .vditor-reset') || document.querySelector('.vditor-reset');
                    const rect = resetEl.getBoundingClientRect();
                    const centerDiff = Math.abs((rect.left + rect.right) / 2 - window.innerWidth / 2);
                    window.markScopeApp.exitReaderMode();
                    return { width: rect.width, centerDiff, ok: centerDiff <= 5 && Math.abs(rect.width - 880) <= 30 };
                })()
                """,
                "awaitPromise": True,
                "returnByValue": True,
            }); msg_id += 1
            v3 = get_eval_value(res3, {})
            print(f"[Check 3] {v3}")
            assert v3.get("ok") is True

            res4 = await send_cmd(ws, msg_id, "Runtime.evaluate", {
                "expression": """
                (() => {
                    const dc = document.querySelector('.ms-outline-dashes');
                    const style = window.getComputedStyle(dc);
                    const rect = dc.getBoundingClientRect();
                    const distFromRight = window.innerWidth - rect.right;
                    return {
                        distFromRight,
                        isClearFromScrollbar: distFromRight >= 20,
                        noHardBorder: style.border.includes('0px') || style.border.includes('none'),
                        noHardShadow: style.boxShadow === 'none'
                    };
                })()
                """,
                "returnByValue": True,
            }); msg_id += 1
            v4 = get_eval_value(res4, {})
            print(f"[Check 4] {v4}")
            assert v4.get("isClearFromScrollbar") and v4.get("noHardBorder") and v4.get("noHardShadow")

            res5 = await send_cmd(ws, msg_id, "Runtime.evaluate", {
                "expression": """
                (() => {
                    const topDash = document.querySelector('.ms-dash.level-top').getBoundingClientRect();
                    const subDash = document.querySelector('.ms-dash.level-sub').getBoundingClientRect();
                    return {
                        topLonger: topDash.width > subDash.width,
                        isFlushRight: Math.abs(topDash.right - subDash.right) <= 1.5
                    };
                })()
                """,
                "returnByValue": True,
            }); msg_id += 1
            v5 = get_eval_value(res5, {})
            print(f"[Check 5] {v5}")
            assert v5.get("topLonger") and v5.get("isFlushRight")

            snap = await send_cmd(ws, msg_id, "Page.captureScreenshot", {"format": "png"})
            if snap.get("result", {}).get("data"):
                (PROJECT_DIR / "floating_toolbar_centered_verified.png").write_bytes(base64.b64decode(snap["result"]["data"]))

            print("[PASS] Floating toolbar & reader mode tests all passed!")
            return True


if __name__ == "__main__":
    asyncio.run(verify())
