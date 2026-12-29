# -*- coding: utf-8 -*-
"""
Verification test specifically targeting CHANGELOG.md table rendering:
- Eliminates horizontal scrollbar
- Adaptive column balancing on real-world long milestone text
- Interactive column resize handle functionality
- Double-click reset
"""
import asyncio
import base64
import sys
import websockets

from test_common import BrowserSession, HTML_URI, PROJECT_DIR, ROOT_DIR, get_eval_value, send_cmd

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

CHANGELOG_PATH = ROOT_DIR / "Project" / "CHANGELOG.md"
if not CHANGELOG_PATH.exists():
    CHANGELOG_PATH = ROOT_DIR / "Deliverables" / "ChangeRelease.md"


def log(msg):
    print(msg, flush=True)


async def verify():
    with BrowserSession(window_size="1280,850") as session:
        ws_url = session.wait_for_ws_url()
        async with websockets.connect(ws_url, max_size=50 * 1024 * 1024) as ws:
            msg_id = 1
            await send_cmd(ws, msg_id, "Page.enable"); msg_id += 1
            await send_cmd(ws, msg_id, "Runtime.enable"); msg_id += 1

            log(f"Navigating to {HTML_URI}...")
            await send_cmd(ws, msg_id, "Page.navigate", {"url": HTML_URI}); msg_id += 1
            await asyncio.sleep(2.0)

            changelog_text = CHANGELOG_PATH.read_text(encoding="utf-8")

            # Safely pass changelog text as an argument via Runtime.callFunctionOn
            obj_res = await send_cmd(ws, msg_id, "Runtime.evaluate", {
                "expression": "window.markScopeApp",
                "returnByValue": False,
            }); msg_id += 1
            app_obj_id = obj_res["result"]["result"]["objectId"]

            log("Loading CHANGELOG.md into Mark Scope...")
            await send_cmd(ws, msg_id, "Runtime.callFunctionOn", {
                "objectId": app_obj_id,
                "functionDeclaration": "function(text, name) { this.loadDocument(text, name); }",
                "arguments": [{"value": changelog_text}, {"value": "CHANGELOG.md"}],
            }); msg_id += 1
            await asyncio.sleep(1.2)

            log("\n[Check 1] Inspecting CHANGELOG Table in DOM...")
            res1 = await send_cmd(ws, msg_id, "Runtime.evaluate", {
                "expression": """
                (() => {
                    const table = document.querySelector('table');
                    if (!table) return { error: 'No table found in CHANGELOG.md' };
                    const ths = Array.from(table.querySelectorAll('th'));
                    const cols = Array.from(table.querySelectorAll('col'));
                    const resizers = Array.from(table.querySelectorAll('.ms-col-resizer'));
                    return {
                        colCount: ths.length,
                        colWidths: (cols.length > 0 ? cols : ths).map(c => c.style.width),
                        tableDisplay: window.getComputedStyle(table).display,
                        tableLayout: window.getComputedStyle(table).tableLayout,
                        scrollWidth: table.scrollWidth,
                        clientWidth: table.clientWidth,
                        hasHorizontalOverflow: table.scrollWidth > table.clientWidth + 2,
                        resizerCount: resizers.length,
                        resizerHeights: resizers.map(r => r.offsetHeight)
                    };
                })()
                """,
                "returnByValue": True,
            }); msg_id += 1
            val1 = get_eval_value(res1, {})
            log(f"CHANGELOG Table Data: {val1}")

            assert val1.get("colCount") == 4, "Expected 4 columns in CHANGELOG table"
            assert val1.get("tableDisplay") == "table", "Expected display: table"
            assert val1.get("tableLayout") == "fixed", "Expected table-layout: fixed"
            assert val1.get("hasHorizontalOverflow") is False, "Expected ZERO horizontal scrollbar on table!"
            assert all(h > 15 for h in val1.get("resizerHeights", [])), "Expected all resizer handles to have height > 15px!"

            log("\n[Check 2] Simulating Column Drag Resizing...")
            res2 = await send_cmd(ws, msg_id, "Runtime.evaluate", {
                "expression": """
                (() => {
                    const table = document.querySelector('table');
                    const resizer = table.querySelector('.ms-col-resizer');
                    if (!resizer) return { error: 'No resizer' };
                    const rect = resizer.getBoundingClientRect();
                    const startX = rect.left + rect.width / 2;
                    const startY = rect.top + rect.height / 2;
                    resizer.dispatchEvent(new MouseEvent('mousedown', { clientX: startX, clientY: startY, bubbles: true, cancelable: true }));
                    window.dispatchEvent(new MouseEvent('mousemove', { clientX: startX + 50, clientY: startY, bubbles: true, cancelable: true }));
                    window.dispatchEvent(new MouseEvent('mouseup', { clientX: startX + 50, clientY: startY, bubbles: true, cancelable: true }));
                    const cols = Array.from(table.querySelectorAll('col'));
                    return {
                        col0Width: cols[0] ? cols[0].style.width : '',
                        col1Width: cols[1] ? cols[1].style.width : '',
                        customSet: table.dataset.customColWidths === 'true'
                    };
                })()
                """,
                "returnByValue": True,
            }); msg_id += 1
            val2 = get_eval_value(res2, {})
            log(f"Drag resize result: {val2}")
            assert val2.get("customSet") is True

            log("\n[Check 3] Simulating Double-Click to Reset Balanced Widths...")
            res3 = await send_cmd(ws, msg_id, "Runtime.evaluate", {
                "expression": """
                (() => {
                    const table = document.querySelector('table');
                    const resizer = table.querySelector('.ms-col-resizer');
                    resizer.dispatchEvent(new MouseEvent('dblclick', { bubbles: true, cancelable: true }));
                    const cols = Array.from(table.querySelectorAll('col'));
                    return {
                        colWidthsAfterReset: cols.map(c => c.style.width),
                        customCleared: !table.dataset.customColWidths
                    };
                })()
                """,
                "returnByValue": True,
            }); msg_id += 1
            val3 = get_eval_value(res3, {})
            log(f"Reset result: {val3}")
            assert val3.get("customCleared") is True

            await send_cmd(ws, msg_id, "Runtime.evaluate", {
                "expression": "document.querySelector('table').scrollIntoView({ behavior: 'instant', block: 'center' })"
            }); msg_id += 1
            await asyncio.sleep(0.4)

            snap_res = await send_cmd(ws, msg_id, "Page.captureScreenshot", {"format": "png"})
            img_b64 = snap_res.get("result", {}).get("data", "")
            if img_b64:
                (PROJECT_DIR / "changelog_table_verified.png").write_bytes(base64.b64decode(img_b64))

            log("[PASS] CHANGELOG table tests all passed!")
            return True


if __name__ == "__main__":
    asyncio.run(verify())
