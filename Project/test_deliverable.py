# -*- coding: utf-8 -*-
"""
End-to-End Verification Test for Deliverables/MarkScope.html
Validates core rendering, outline panel, stats tab, mode indicator, version button,
and the read-only About & Diagnostics modal without --disable-web-security.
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

            info = {}
            for _ in range(25):
                await asyncio.sleep(0.4)
                res = await send_cmd(ws, mid, "Runtime.evaluate", {
                    "expression": """
                    (() => ({
                        title: document.title,
                        docTitle: document.getElementById('current-doc-title')?.textContent || '',
                        vditorHtmlLen: document.getElementById('vditor-container')?.innerHTML.length || 0,
                        outlineCount: document.querySelectorAll('.float-outline-item').length,
                        statChars: document.getElementById('stat-val-chars')?.textContent || '',
                        statWords: document.getElementById('stat-val-words')?.textContent || '',
                        statMode: document.getElementById('stat-mode')?.textContent || '',
                        statVersion: document.getElementById('stat-app-version')?.textContent || '',
                        lastSaved: document.getElementById('stat-val-last-saved')?.textContent || ''
                    }))()
                    """,
                    "returnByValue": True,
                })
                mid += 1
                info = get_eval_value(res, {})
                if info.get("vditorHtmlLen", 0) > 10000 and info.get("outlineCount", 0) > 0:
                    break

            assert info.get("vditorHtmlLen", 0) > 10000, f"Vditor failed to render: {info}"
            assert info.get("outlineCount", 0) > 0, f"Outline items missing: {info}"
            assert info.get("statMode"), f"Mode indicator missing: {info}"
            assert "v1." in info.get("statVersion", ""), f"Version missing: {info}"
            assert info.get("lastSaved") == "-", f"Expected initial lastSaved='-', got {info.get('lastSaved')}"

            # Open and close Diagnostics Modal
            diag_res = await send_cmd(ws, mid, "Runtime.evaluate", {
                "expression": """
                (() => {
                    document.getElementById('stat-app-version').click();
                    const open = document.getElementById('ms-diag-backdrop').classList.contains('show');
                    const text = document.getElementById('ms-diag-body').textContent;
                    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
                    const closed = !document.getElementById('ms-diag-backdrop').classList.contains('show');
                    return { open, closed, hasVersion: text.includes('v1.'), hasLicense: text.includes('THIRD_PARTY_NOTICES') };
                })()
                """,
                "returnByValue": True,
            })
            mid += 1
            diag = get_eval_value(diag_res, {})
            assert diag.get("open") is True and diag.get("closed") is True, f"Diagnostics modal toggle failed: {diag}"
            assert diag.get("hasVersion") is True and diag.get("hasLicense") is True, f"Diagnostics content incomplete: {diag}"

            snap = await send_cmd(ws, mid, "Page.captureScreenshot", {"format": "png"})
            img_b64 = snap.get("result", {}).get("data", "")
            if img_b64:
                out_png = PROJECT_DIR / "mark_scope_production.png"
                out_png.write_bytes(base64.b64decode(img_b64))
                print(f"Screenshot saved to: {out_png}")

            print(f"[PASS] Deliverable verification passed: {info}")
            return True


if __name__ == "__main__":
    asyncio.run(verify())
