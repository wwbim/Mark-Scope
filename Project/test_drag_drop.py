# -*- coding: utf-8 -*-
"""
Verification test for drag and drop file loading in Deliverables/MarkScope.html.
"""
import asyncio
import json
import sys
import websockets

from test_common import BrowserSession, HTML_URI, get_eval_value, send_cmd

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
            await asyncio.sleep(2.0)

            res1 = await send_cmd(ws, mid, "Runtime.evaluate", {
                "expression": """
                (() => {
                  const dt = new DataTransfer();
                  const file = new File(["# 拖拽测试内容\\n\\n来自拖放测试文件。"], "test_drag.md", { type: "text/markdown" });
                  dt.items.add(file);
                  window.dispatchEvent(new DragEvent('dragenter', { dataTransfer: dt, bubbles: true, cancelable: true }));
                  return document.getElementById('drag-drop-overlay').style.display;
                })()
                """,
                "returnByValue": True,
            }); mid += 1
            overlay_after_enter = get_eval_value(res1)
            print(f"Overlay on dragenter: {overlay_after_enter}")
            assert overlay_after_enter == "flex"

            await send_cmd(ws, mid, "Runtime.evaluate", {
                "expression": """
                (() => {
                  const dt = new DataTransfer();
                  const file = new File(["# 拖拽测试成功\\n\\n文件已成功加载！"], "test_drag.md", { type: "text/markdown" });
                  dt.items.add(file);
                  window.dispatchEvent(new DragEvent('drop', { dataTransfer: dt, bubbles: true, cancelable: true }));
                })()
                """,
            }); mid += 1
            await asyncio.sleep(0.5)

            res3 = await send_cmd(ws, mid, "Runtime.evaluate", {
                "expression": """
                JSON.stringify({
                  overlayDisplay: document.getElementById('drag-drop-overlay').style.display,
                  docTitle: document.getElementById('current-doc-title').textContent,
                  contentPreview: window.markScopeApp ? window.markScopeApp.getContent().substring(0, 50) : ''
                })
                """,
                "returnByValue": True,
            })
            state = json.loads(get_eval_value(res3, "{}"))
            print(f"State after drop: {state}")
            assert state.get("overlayDisplay") == "none"
            assert state.get("docTitle") == "test_drag.md"
            assert "拖拽测试成功" in state.get("contentPreview", "")
            print("[PASS] Drag & drop verification passed!")
            return True


if __name__ == "__main__":
    asyncio.run(verify())
