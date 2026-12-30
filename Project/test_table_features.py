# -*- coding: utf-8 -*-
"""
Automated verification for:
1. Table Balancing & Resizer Handles
2. Table-Only Breakout Full Width (#ms-table-floating-pill / .btn-pill-breakout)
3. Global Full-Width Mode (#btn-toggle-full-width)
4. 12-column wide table regression (no zero/negative column widths)
"""
import asyncio
import base64
import json
import sys
import websockets

from test_common import BrowserSession, HTML_URI, PROJECT_DIR, get_eval_value, send_cmd

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")


async def verify():
    with BrowserSession(window_size="1280,800") as session:
        ws_url = session.wait_for_ws_url()
        async with websockets.connect(ws_url, max_size=50 * 1024 * 1024) as ws:
            mid = 1
            await send_cmd(ws, mid, "Page.enable"); mid += 1
            await send_cmd(ws, mid, "Runtime.enable"); mid += 1
            await send_cmd(ws, mid, "Page.navigate", {"url": HTML_URI}); mid += 1
            await asyncio.sleep(2.2)

            # 1. Table Balancing & Resizer Handles
            r1 = await send_cmd(ws, mid, "Runtime.evaluate", {
                "expression": """
                (() => {
                    const table = document.querySelector('table');
                    if (!table) return { error: 'No table found' };
                    const ths = Array.from(table.querySelectorAll('th'));
                    const pill = document.getElementById('ms-table-floating-pill');
                    return {
                        colCount: ths.length,
                        widths: ths.map(th => th.style.width),
                        tableLayout: table.style.tableLayout,
                        resizerCount: table.querySelectorAll('.ms-col-resizer').length,
                        hasFloatingPill: !!pill,
                        hasBreakoutBtn: !!pill?.querySelector('.btn-pill-breakout'),
                        hasBalanceBtn: !!pill?.querySelector('.btn-pill-balance'),
                    };
                })()
                """,
                "returnByValue": True,
            }); mid += 1
            v1 = get_eval_value(r1, {})
            print(f"[Check 1] {v1}")
            assert v1.get("colCount", 0) >= 3
            assert v1.get("tableLayout") == "fixed"
            assert v1.get("resizerCount", 0) == v1.get("colCount") - 1
            assert v1.get("hasFloatingPill") and v1.get("hasBreakoutBtn") and v1.get("hasBalanceBtn")

            # 2. Table-Only Breakout Full Width via floating pill
            r2 = await send_cmd(ws, mid, "Runtime.evaluate", {
                "expression": """
                (() => {
                    const table = document.querySelector('table');
                    window.markScopeApp.tableManager.showFloatingPillForTable(table);
                    const btn = document.querySelector('#ms-table-floating-pill .btn-pill-breakout');
                    const beforeWidth = table.offsetWidth;
                    btn.click();
                    const afterWidth = table.offsetWidth;
                    const isBreakout = table.classList.contains('table-breakout-full');
                    btn.click(); // restore
                    return { beforeWidth, afterWidth, isBreakout };
                })()
                """,
                "returnByValue": True,
            }); mid += 1
            v2 = get_eval_value(r2, {})
            print(f"[Check 2] {v2}")
            assert v2.get("isBreakout") is True
            assert v2.get("afterWidth", 0) >= v2.get("beforeWidth", 0)

            # 3. Global Full-Width Mode
            r3 = await send_cmd(ws, mid, "Runtime.evaluate", {
                "expression": """
                (() => {
                    const btn = document.getElementById('btn-toggle-full-width');
                    btn.click();
                    return {
                        isFull: document.body.classList.contains('mode-full-width'),
                        ariaPressed: btn.getAttribute('aria-pressed'),
                        btnText: btn.textContent.trim()
                    };
                })()
                """,
                "returnByValue": True,
            }); mid += 1
            v3 = get_eval_value(r3, {})
            print(f"[Check 3] {v3}")
            assert v3.get("isFull") is True and v3.get("ariaPressed") == "true"

            # 4. 12-column wide table regression (every col pct must be strictly positive)
            headers = "| " + " | ".join(f"C{i}" for i in range(1, 13)) + " |"
            sep = "| " + " | ".join("---" for _ in range(12)) + " |"
            row = "| " + " | ".join(f"v{i}" for i in range(1, 13)) + " |"
            md12 = f"# Wide Table\n\n{headers}\n{sep}\n{row}\n"
            r4 = await send_cmd(ws, mid, "Runtime.evaluate", {
                "expression": f"""
                (async () => {{
                    window.markScopeApp.loadDocument({json.dumps(md12)}, 'wide12.md');
                    await new Promise(r => setTimeout(r, 400));
                    const table = document.querySelector('table');
                    const cols = Array.from(table.rows[0].cells).map(th => parseFloat(th.style.width));
                    const hasColgroup = !!table.querySelector('colgroup');
                    const md = window.markScopeApp.getContent();
                    const preservesMd = md.includes('C1') && md.includes('C12') && md.includes('v12');
                    const sum = cols.reduce((a, b) => a + b, 0);
                    return {{ count: cols.length, cols, minPct: Math.min(...cols), sum, hasColgroup, preservesMd }};
                }})()
                """,
                "awaitPromise": True,
                "returnByValue": True,
            }); mid += 1
            v4 = get_eval_value(r4, {})
            print(f"[Check 4] 12-col table: {v4}")
            assert v4.get("count") == 12
            assert v4.get("minPct", 0) > 0, f"Found non-positive column width: {v4}"
            assert abs(v4.get("sum", 0) - 100) <= 0.1, f"Column widths do not sum to 100: {v4}"
            assert v4.get("hasColgroup") is False, f"Unexpected <colgroup> inside editable table: {v4}"
            assert v4.get("preservesMd") is True, f"Lute dropped 12-col table on getContent(): {v4}"

            snap = await send_cmd(ws, mid, "Page.captureScreenshot", {"format": "png"})
            img_b64 = snap.get("result", {}).get("data", "")
            if img_b64:
                (PROJECT_DIR / "table_and_fullwidth_verified.png").write_bytes(base64.b64decode(img_b64))

            print("[PASS] All 4 table feature & regression checks passed!")
            return True


if __name__ == "__main__":
    asyncio.run(verify())
