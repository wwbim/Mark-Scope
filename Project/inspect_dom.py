# -*- coding: utf-8 -*-
"""Quick DOM geometry inspector for Deliverables/MarkScope.html."""
import asyncio
import sys
import websockets

from test_common import BrowserSession, HTML_URI, get_eval_value, send_cmd

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")


async def run():
    with BrowserSession(window_size="1280,800") as session:
        ws_url = session.wait_for_ws_url()
        async with websockets.connect(ws_url, max_size=50 * 1024 * 1024) as ws:
            await send_cmd(ws, 1, "Page.navigate", {"url": HTML_URI})
            await asyncio.sleep(2.0)
            res = await send_cmd(ws, 2, "Runtime.evaluate", {
                "expression": """
                JSON.stringify((() => {
                    const el = document.getElementById('vditor-container');
                    const table = el.querySelector('table');
                    return {
                        tableParentTag: table ? table.parentElement.tagName : 'no table',
                        tableParentClass: table ? table.parentElement.className : 'no table',
                        tableWidth: table ? table.offsetWidth : 0,
                        contentWidth: document.querySelector('.vditor-content')?.offsetWidth || 0,
                        irWidth: document.querySelector('.vditor-ir')?.offsetWidth || 0
                    };
                })())
                """,
                "returnByValue": True,
            })
            print(get_eval_value(res))


if __name__ == "__main__":
    asyncio.run(run())
