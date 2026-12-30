# -*- coding: utf-8 -*-
"""
Mark Scope - Batch 5 Runtime Verification Matrix (22 items)
Covers:
  Group A (Robustness):   ROB-V1 ~ ROB-V6
  Group B (Security):     SEC-V1 ~ SEC-V5
  Group C (UI / A11y):    UI-V1  ~ UI-V6
  Group D (Build / PWA):  BLD-V1 ~ BLD-V5

Usage:
  python Project/test_runtime_matrix.py [--artifact-dir PATH] [--only ID1,ID2]
"""
import argparse
import asyncio
import base64
import functools
import hashlib
import http.server
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request

try:
    import websockets
except ImportError:
    print("ERROR: websockets is required. Install via: pip install -r Project/requirements-dev.txt", file=sys.stderr)
    sys.exit(1)

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from test_common import (  # noqa: E402
    BrowserSession,
    HTML_PATH,
    HTML_URI,
    PROJECT_DIR,
    ROOT_DIR,
    ReusableTCPServer,
    find_free_port,
)


class CDPClient:
    """Async CDP WebSocket client that cleanly separates command responses and events."""

    def __init__(self, ws):
        self.ws = ws
        self._msg_id = 0
        self._pending = {}
        self.events = []
        self._capture_events = False
        self._reader_task = asyncio.create_task(self._reader())

    async def _reader(self):
        try:
            async for raw in self.ws:
                data = json.loads(raw)
                if "id" in data:
                    fut = self._pending.pop(data["id"], None)
                    if fut and not fut.done():
                        fut.set_result(data)
                elif self._capture_events:
                    self.events.append(data)
        except asyncio.CancelledError:
            pass
        except Exception as exc:
            for fut in self._pending.values():
                if not fut.done():
                    fut.set_exception(exc)
            self._pending.clear()

    def clear_events(self):
        self.events.clear()

    def set_capture(self, enabled):
        self._capture_events = bool(enabled)

    async def send(self, method, params=None, timeout=20.0):
        self._msg_id += 1
        mid = self._msg_id
        fut = asyncio.get_running_loop().create_future()
        self._pending[mid] = fut
        payload = {"id": mid, "method": method}
        if params is not None:
            payload["params"] = params
        await self.ws.send(json.dumps(payload))
        return await asyncio.wait_for(fut, timeout=timeout)

    async def eval(self, expression, await_promise=False, timeout=20.0):
        res = await self.send(
            "Runtime.evaluate",
            {
                "expression": expression,
                "returnByValue": True,
                "awaitPromise": await_promise,
            },
            timeout=timeout,
        )
        if "error" in res:
            raise RuntimeError(f"CDP Runtime.evaluate error: {res['error']}")
        result = res.get("result", {})
        if "exceptionDetails" in result:
            raise RuntimeError(f"JS exception: {result['exceptionDetails']}")
        val_obj = result.get("result", {})
        return val_obj.get("value")

    async def wait_ready(self, timeout=25.0):
        deadline = asyncio.get_running_loop().time() + timeout
        while asyncio.get_running_loop().time() < deadline:
            ready = await self.eval(
                "!!(window.markScopeApp && window.markScopeApp.vditor && document.querySelector('.vditor-toolbar'))"
            )
            if ready:
                return True
            await asyncio.sleep(0.25)
        raise TimeoutError("Timed out waiting for MarkScopeApp / Vditor initialization")

    async def screenshot(self, out_path):
        res = await self.send("Page.captureScreenshot", {"format": "png"}, timeout=20.0)
        data = base64.b64decode(res["result"]["data"])
        pathlib.Path(out_path).write_bytes(data)
        return len(data)

    async def close(self):
        self._reader_task.cancel()
        try:
            await self._reader_task
        except asyncio.CancelledError:
            pass


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass


def start_static_server(directory):
    port = find_free_port()
    handler = functools.partial(QuietHandler, directory=str(directory))
    server = ReusableTCPServer(("127.0.0.1", port), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, port


def find_firefox():
    candidates = [
        r"C:\Program Files\Mozilla Firefox\firefox.exe",
        r"C:\Program Files (x86)\Mozilla Firefox\firefox.exe",
    ]
    for p in candidates:
        if os.path.exists(p):
            return p
    return shutil.which("firefox")


def should_run(item_id, only_set):
    return not only_set or item_id in only_set


def record(results, item_id, status, detail, evidence=None):
    results[item_id] = {
        "status": status,
        "detail": detail,
        "evidence": evidence or {},
    }
    print(f"[{status:4s}] {item_id}: {detail}")


async def run_group_file_checks(artifact_dir, only_set, results):
    """Runs checks against Deliverables/MarkScope.html over file:///."""
    download_dir = tempfile.mkdtemp(prefix="markscope_dl_")
    try:
        with BrowserSession(window_size="1440,900", start_url=HTML_URI) as sess:
            ws_url = sess.wait_for_ws_url()
            async with websockets.connect(ws_url, max_size=32 * 1024 * 1024) as ws:
                cdp = CDPClient(ws)
                try:
                    await cdp.send("Page.enable")
                    await cdp.send("Runtime.enable")
                    await cdp.send("Network.enable")
                    await cdp.send(
                        "Browser.setDownloadBehavior",
                        {"behavior": "allow", "downloadPath": download_dir},
                    )
                    cdp.set_capture(True)
                    await cdp.wait_ready()
                    await asyncio.sleep(0.8)

                    # ---------------- SEC-V1 ----------------
                    if should_run("SEC-V1", only_set):
                        cdp.clear_events()
                        await cdp.eval(
                            """
                            (async () => {
                                const app = window.markScopeApp;
                                app.toggleTheme();
                                await new Promise(r => setTimeout(r, 400));
                                app.toggleTheme();
                                await new Promise(r => setTimeout(r, 400));
                                app.switchEditorMode('wysiwyg');
                                await new Promise(r => setTimeout(r, 500));
                                app.switchEditorMode('sv');
                                await new Promise(r => setTimeout(r, 500));
                                app.switchEditorMode('ir');
                                await new Promise(r => setTimeout(r, 600));
                                app.loadDocument('# Offline Test\\n\\nEmoji :smile:\\n\\n$$\\\\ce{H2O}$$\\n\\n```zig\\nconst x: i32 = 42;\\n```\\n', 'sec_v1.md');
                                await new Promise(r => setTimeout(r, 1000));
                                return true;
                            })()
                            """,
                            await_promise=True,
                            timeout=30.0,
                        )
                        ext_reqs = []
                        cdn_reqs = []
                        for ev in cdp.events:
                            if ev.get("method") == "Network.requestWillBeSent":
                                url = ev["params"]["request"]["url"]
                                if url.startswith(("http://", "https://")):
                                    ext_reqs.append(url)
                                    if "unpkg.com" in url or "jsdelivr.net" in url:
                                        cdn_reqs.append(url)
                        status = "PASS" if len(ext_reqs) == 0 else "FAIL"
                        record(
                            results,
                            "SEC-V1",
                            status,
                            f"External HTTP(S) requests={len(ext_reqs)}, CDN={len(cdn_reqs)}",
                            {"external_requests": ext_reqs, "cdn_requests": cdn_reqs},
                        )

                    # ---------------- SEC-V2 ----------------
                    if should_run("SEC-V2", only_set):
                        ev = await cdp.eval(
                            """
                            (async () => {
                                window.__secV2Xss = 0;
                                const md = '# <img src=x onerror="window.__secV2Xss=1">\\n\\n# " onmouseover="window.__secV2Xss=2"\\n\\nParagraph';
                                window.markScopeApp.loadDocument(md, 'xss_outline.md');
                                await new Promise(r => setTimeout(r, 500));
                                const tree = document.getElementById('float-outline-list');
                                const dashes = document.getElementById('ms-outline-dashes');
                                const treeImgs = tree ? tree.querySelectorAll('img').length : -1;
                                const dashImgs = dashes ? dashes.querySelectorAll('img').length : -1;
                                const treeText = tree ? tree.textContent : '';
                                return {
                                    xss: window.__secV2Xss,
                                    treeImgs,
                                    dashImgs,
                                    hasLiteralImg: treeText.includes('<img'),
                                    treeText
                                };
                            })()
                            """,
                            await_promise=True,
                        )
                        ok = ev["xss"] == 0 and ev["treeImgs"] == 0 and ev["dashImgs"] == 0
                        record(
                            results,
                            "SEC-V2",
                            "PASS" if ok else "FAIL",
                            f"xss={ev['xss']}, treeImgs={ev['treeImgs']}, dashImgs={ev['dashImgs']}, literalText={ev['hasLiteralImg']}",
                            ev,
                        )

                    # ---------------- SEC-V3 ----------------
                    if should_run("SEC-V3", only_set):
                        ev = await cdp.eval(
                            """
                            (async () => {
                                window.__secV3Xss = 0;
                                const md = '# Mermaid Security\\n\\n```mermaid\\ngraph TD\\n  A[Click Me] --> B["<img src=x onerror=window.__secV3Xss=2>"]\\n  click A "javascript:window.__secV3Xss=1"\\n```\\n';
                                window.markScopeApp.loadDocument(md, 'mermaid_sec.md');
                                await new Promise(r => setTimeout(r, 1500));
                                const svgs = Array.from(document.querySelectorAll('#vditor-container .language-mermaid svg'));
                                const anchors = svgs.flatMap(s => Array.from(s.querySelectorAll('a')));
                                const jsLinks = anchors.filter(a => {
                                    const h = (a.getAttribute('href') || a.getAttribute('xlink:href') || '').trim().toLowerCase();
                                    return h.startsWith('javascript:');
                                }).length;
                                const onerrorEls = svgs.flatMap(s => Array.from(s.querySelectorAll('[onerror]'))).length;
                                // Attempt clicking any anchor inside SVG
                                anchors.forEach(a => { try { a.dispatchEvent(new MouseEvent('click', {bubbles: true})); } catch (e) {} });
                                await new Promise(r => setTimeout(r, 200));
                                return {
                                    secured: !!(window.mermaid && window.mermaid.__msSecured),
                                    svgCount: svgs.length,
                                    jsLinks,
                                    onerrorEls,
                                    xss: window.__secV3Xss
                                };
                            })()
                            """,
                            await_promise=True,
                        )
                        ok = ev["secured"] and ev["svgCount"] >= 1 and ev["jsLinks"] == 0 and ev["onerrorEls"] == 0 and ev["xss"] == 0
                        record(
                            results,
                            "SEC-V3",
                            "PASS" if ok else "FAIL",
                            f"secured={ev['secured']}, svgCount={ev['svgCount']}, jsLinks={ev['jsLinks']}, onerrorEls={ev['onerrorEls']}, xss={ev['xss']}",
                            ev,
                        )

                    # ---------------- SEC-V4 ----------------
                    if should_run("SEC-V4", only_set):
                        cdp.clear_events()
                        await cdp.eval(
                            """
                            (async () => {
                                window.markScopeApp.loadDocument('# Tracker\\n\\n![track](https://example.com/b5-track.png)\\n', 'tracker.md');
                                await new Promise(r => setTimeout(r, 1200));
                                return true;
                            })()
                            """,
                            await_promise=True,
                        )
                        track_req_ids = {}
                        blocked_reasons = []
                        for ev in cdp.events:
                            m = ev.get("method")
                            if m == "Network.requestWillBeSent":
                                url = ev["params"]["request"]["url"]
                                if "example.com/b5-track.png" in url:
                                    track_req_ids[ev["params"]["requestId"]] = url
                            elif m == "Network.loadingFailed":
                                rid = ev["params"]["requestId"]
                                if rid in track_req_ids:
                                    blocked_reasons.append(ev["params"].get("blockedReason"))
                        ok = len(track_req_ids) >= 1 and all(r == "csp" for r in blocked_reasons) and len(blocked_reasons) == len(track_req_ids)
                        record(
                            results,
                            "SEC-V4",
                            "PASS" if ok else "FAIL",
                            f"matched={len(track_req_ids)}, blockedReasons={blocked_reasons}",
                            {"requests": list(track_req_ids.values()), "blockedReasons": blocked_reasons},
                        )

                    # ---------------- SEC-V5 ----------------
                    if should_run("SEC-V5", only_set):
                        ev = await cdp.eval(
                            """
                            (async () => {
                                const app = window.markScopeApp;
                                const fio = app.fileIO;
                                const origDownload = fio.downloadBlob;
                                const origGetHTML = app.vditor.getHTML.bind(app.vditor);
                                const origName = app.currentFileName;
                                let captured = [];
                                fio.downloadBlob = (content, name, mime) => { captured.push({content, name, mime}); };

                                // Case 1: malicious filename + malicious HTML
                                app.currentFileName = 'evil</title><script>window.__expXss=1</script>.md';
                                app.vditor.getHTML = async () => '<p>safe</p><script>window.__expXss=2</script><img src="x" onerror="window.__expXss=3"><a href="javascript:alert(1)">bad</a><img src="https://example.com/p.png"><iframe src="https://evil.test"></iframe>';
                                await fio.exportHTML();
                                const html1 = captured.length ? captured[0].content : '';

                                // Case 2: getHTML throws
                                captured = [];
                                app.vditor.getHTML = async () => { throw new Error('Simulated render error'); };
                                await fio.exportHTML();
                                const case2Downloads = captured.length;
                                const toasts = Array.from(document.querySelectorAll('.toast-item')).map(t => t.textContent);

                                fio.downloadBlob = origDownload;
                                app.vditor.getHTML = origGetHTML;
                                app.currentFileName = origName;

                                const hasCsp = html1.includes("script-src 'none'");
                                const titleEscaped = html1.includes('<title>evil&lt;/title&gt;&lt;script&gt;');
                                const hasScriptTag = /<script\\b/i.test(html1);
                                const hasOnerror = /\\bonerror\\s*=/i.test(html1);
                                const hasJsHref = /javascript:/i.test(html1);
                                const hasRemoteImg = /https:\\/\\/example\\.com/i.test(html1);
                                const hasIframe = /<iframe\\b/i.test(html1);
                                const errorToastShown = toasts.some(t => t.includes('导出 HTML 失败'));

                                return {
                                    hasCsp, titleEscaped, hasScriptTag, hasOnerror,
                                    hasJsHref, hasRemoteImg, hasIframe,
                                    case2Downloads, errorToastShown
                                };
                            })()
                            """,
                            await_promise=True,
                        )
                        ok = (
                            ev["hasCsp"]
                            and ev["titleEscaped"]
                            and not ev["hasScriptTag"]
                            and not ev["hasOnerror"]
                            and not ev["hasJsHref"]
                            and not ev["hasRemoteImg"]
                            and not ev["hasIframe"]
                            and ev["case2Downloads"] == 0
                            and ev["errorToastShown"]
                        )
                        record(
                            results,
                            "SEC-V5",
                            "PASS" if ok else "FAIL",
                            f"csp={ev['hasCsp']}, titleEsc={ev['titleEscaped']}, script={ev['hasScriptTag']}, onerror={ev['hasOnerror']}, jsHref={ev['hasJsHref']}, remoteImg={ev['hasRemoteImg']}, iframe={ev['hasIframe']}, throwDL={ev['case2Downloads']}, errToast={ev['errorToastShown']}",
                            ev,
                        )

                    # ---------------- ROB-V2 & BLD-V3 ----------------
                    if should_run("ROB-V2", only_set) or should_run("BLD-V3", only_set):
                        ev = await cdp.eval(
                            """
                            (async () => {
                                const app = window.markScopeApp;
                                const md = ['# Section 1', 'Intro text.', '', '| A | B | C |', '|---|---|---|', '| 1 | 2 | 3 |', '', '## Section 2', 'Body 2', '', '## Section 3', 'Body 3'].join('\\n') + '\\n\\n' + Array.from({length: 40}, (_, i) => `Paragraph line ${i + 1} with content.`).join('\\n\\n');
                                app.loadDocument(md, 'mode_switch.md');
                                await new Promise(r => setTimeout(r, 400));

                                const seq = ['wysiwyg', 'sv', 'ir', 'wysiwyg', 'ir'];
                                const trace = [];
                                for (const m of seq) {
                                    app.switchEditorMode(m);
                                    await new Promise(r => setTimeout(r, 450));
                                    const activeBtn = document.querySelector('.mode-btn.active');
                                    const statMode = document.getElementById('stat-mode')?.textContent?.trim();
                                    const nativeEditMode = document.querySelectorAll('.vditor-toolbar [data-type="edit-mode"]').length;
                                    trace.push({
                                        target: m,
                                        appMode: app.currentMode,
                                        btnMode: activeBtn?.getAttribute('data-mode'),
                                        statMode,
                                        nativeEditMode,
                                        hasIconScript: !!document.getElementById('vditorIconScript'),
                                        toolbarSvgs: document.querySelectorAll('.vditor-toolbar svg').length
                                    });
                                }
                                await new Promise(r => setTimeout(r, 700));
                                // Scroll test using real scrollable container & content edit check
                                const scroller = document.querySelector('.vditor-ir .vditor-reset') || document.querySelector('.vditor-ir');
                                let scrollMoved = false;
                                if (scroller) {
                                    const before = scroller.scrollTop;
                                    scroller.scrollTop = scroller.scrollHeight;
                                    scroller.dispatchEvent(new Event('scroll', { bubbles: true }));
                                    await new Promise(r => setTimeout(r, 350));
                                    scrollMoved = scroller.scrollTop > before || scroller.scrollHeight <= scroller.clientHeight;
                                }
                                const activeDashIdx = Array.from(document.querySelectorAll('.ms-dash')).findIndex(d => d.classList.contains('active'));
                                const tablesEnhanced = document.querySelectorAll('#vditor-container table.ms-balanced-table').length;
                                const content = app.getContent();
                                const tablePreserved = content.includes('| A | B | C |') || (content.includes('A') && content.includes('| 1 | 2 | 3 |'));
                                return { trace, activeDashIdx, tablesEnhanced, contentLen: content.length, scrollMoved, tablePreserved };
                            })()
                            """,
                            await_promise=True,
                            timeout=30.0,
                        )
                        if should_run("ROB-V2", only_set):
                            all_icons = all(t["hasIconScript"] and t["toolbarSvgs"] > 10 for t in ev["trace"])
                            ok = all_icons and ev["tablesEnhanced"] >= 1 and ev["tablePreserved"] and ev["contentLen"] > 200 and ev["activeDashIdx"] >= 0 and ev["scrollMoved"]
                            record(
                                results,
                                "ROB-V2",
                                "PASS" if ok else "FAIL",
                                f"5x switches ok={all_icons}, tablesEnhanced={ev['tablesEnhanced']}, tablePreserved={ev['tablePreserved']}, activeDashIdx={ev['activeDashIdx']}, scrollMoved={ev['scrollMoved']}, contentLen={ev['contentLen']}",
                                ev,
                            )
                        if should_run("BLD-V3", only_set):
                            zero_native = all(t["nativeEditMode"] == 0 for t in ev["trace"])
                            all_synced = all(t["appMode"] == t["target"] and t["btnMode"] == t["target"] for t in ev["trace"])
                            record(
                                results,
                                "BLD-V3",
                                "PASS" if (zero_native and all_synced) else "FAIL",
                                f"zeroNativeEditMode={zero_native}, allModesSynced={all_synced}",
                                {"trace": ev["trace"]},
                            )

                    # ---------------- ROB-V3 ----------------
                    if should_run("ROB-V3", only_set):
                        ev = await cdp.eval(
                            """
                            (async () => {
                                const header = Array.from({length: 12}, (_, i) => `C${i+1}`).join(' | ');
                                const sep = Array.from({length: 12}, () => '---').join(' | ');
                                const row = Array.from({length: 12}, (_, i) => `V${i+1}`).join(' | ');
                                const md = [
                                    '# Wide & Merged Tables',
                                    '',
                                    `| ${header} |`,
                                    `| ${sep} |`,
                                    `| ${row} |`,
                                    '',
                                    '<table><thead><tr><th colspan="2">Span2</th><th>Single</th></tr></thead><tbody><tr><td rowspan="2">R2</td><td>A</td><td>B</td></tr><tr><td>C</td><td>D</td></tr></tbody></table>'
                                ].join('\\n');
                                window.markScopeApp.loadDocument(md, 'tables_v3.md');
                                await new Promise(r => setTimeout(r, 700));
                                const tables = Array.from(document.querySelectorAll('#vditor-container table'));
                                const wide = tables[0];
                                const merged = tables.find(t => t.querySelector('[colspan], [rowspan]'));
                                const colPcts = wide && wide.rows[0]
                                    ? Array.from(wide.rows[0].cells).map(th => parseFloat(th.style.width))
                                    : [];
                                const sumPct = colPcts.reduce((a, b) => a + b, 0);
                                const minPct = colPcts.length ? Math.min(...colPcts) : 0;
                                const hasColgroup = wide ? !!wide.querySelector('colgroup') : false;
                                const overflow = wide ? (wide.scrollWidth - (wide.parentElement?.clientWidth || wide.clientWidth)) : 999;
                                const mergedOk = !!(merged && merged.querySelector('th[colspan="2"]') && merged.querySelector('td[rowspan="2"]') && !merged.querySelector('colgroup'));
                                const mdAfter = window.markScopeApp.getContent();
                                const mdKeepsWideTable = mdAfter.includes('C1') && mdAfter.includes('C12') && mdAfter.includes('V12');
                                return {
                                    tableCount: tables.length,
                                    colPcts,
                                    sumPct,
                                    minPct,
                                    hasColgroup,
                                    overflow,
                                    mergedOk,
                                    mdKeepsWideTable
                                };
                            })()
                            """,
                            await_promise=True,
                        )
                        ok = len(ev["colPcts"]) == 12 and ev["minPct"] > 0 and abs(ev["sumPct"] - 100) < 0.01 and (not ev["hasColgroup"]) and ev["overflow"] <= 2 and ev["mergedOk"] and ev["mdKeepsWideTable"]
                        record(
                            results,
                            "ROB-V3",
                            "PASS" if ok else "FAIL",
                            f"cols={len(ev['colPcts'])}, min={ev['minPct']}%, sum={ev['sumPct']}%, colgroup={ev['hasColgroup']}, overflow={ev['overflow']}px, mergedPreserved={ev['mergedOk']}, mdKeepsWideTable={ev['mdKeepsWideTable']}",
                            ev,
                        )

                    # ---------------- ROB-V4 ----------------
                    if should_run("ROB-V4", only_set):
                        fname = "markscope_big_10mb.md"
                        target_path = pathlib.Path(download_dir) / fname
                        if target_path.exists():
                            target_path.unlink()
                        t0 = time.time()
                        await cdp.eval(
                            f"""
                            (() => {{
                                const chunk = '0123456789abcdef'.repeat(64) + '\\n'; // 1025 bytes
                                const big = chunk.repeat(10500); // ~10.76 MB
                                window.markScopeApp.fileIO.downloadBlob(big, '{fname}', 'text/markdown;charset=utf-8');
                                return big.length;
                            }})()
                            """
                        )
                        size = 0
                        deadline = time.time() + 15.0
                        while time.time() < deadline:
                            if target_path.exists():
                                sz = target_path.stat().st_size
                                if sz >= 10 * 1024 * 1024:
                                    size = sz
                                    break
                            await asyncio.sleep(0.25)
                        elapsed = round(time.time() - t0, 2)
                        ok = size >= 10 * 1024 * 1024
                        record(
                            results,
                            "ROB-V4",
                            "PASS" if ok else "FAIL",
                            f"downloadedBytes={size}, elapsed={elapsed}s",
                            {"bytes": size, "elapsed_s": elapsed},
                        )

                    # ---------------- ROB-V5 ----------------
                    if should_run("ROB-V5", only_set):
                        ev = await cdp.eval(
                            """
                            (async () => {
                                const overlay = document.getElementById('drag-drop-overlay');
                                // 1. text/plain only drag
                                const dtText = new DataTransfer();
                                dtText.setData('text/plain', 'internal drag text');
                                window.dispatchEvent(new DragEvent('dragenter', { bubbles: true, cancelable: true, dataTransfer: dtText }));
                                const overlayAfterTextEnter = getComputedStyle(overlay).display;
                                window.dispatchEvent(new DragEvent('dragleave', { bubbles: true, cancelable: true, dataTransfer: dtText }));

                                // 2. File drag & drop
                                const dtFile = new DataTransfer();
                                dtFile.items.add(new File(['# Dropped OK\\n\\nhello'], 'dropped_b5.md', { type: 'text/markdown' }));
                                window.dispatchEvent(new DragEvent('dragenter', { bubbles: true, cancelable: true, dataTransfer: dtFile }));
                                const overlayAfterFileEnter = getComputedStyle(overlay).display;
                                window.dispatchEvent(new DragEvent('drop', { bubbles: true, cancelable: true, dataTransfer: dtFile }));
                                await new Promise(r => setTimeout(r, 600));
                                const overlayAfterDrop = getComputedStyle(overlay).display;
                                return {
                                    overlayAfterTextEnter,
                                    overlayAfterFileEnter,
                                    overlayAfterDrop,
                                    fileName: window.markScopeApp.currentFileName,
                                    hasContent: window.markScopeApp.getContent().includes('Dropped OK')
                                };
                            })()
                            """,
                            await_promise=True,
                        )
                        ok = (
                            ev["overlayAfterTextEnter"] == "none"
                            and ev["overlayAfterFileEnter"] == "flex"
                            and ev["overlayAfterDrop"] == "none"
                            and ev["fileName"] == "dropped_b5.md"
                            and ev["hasContent"]
                        )
                        record(
                            results,
                            "ROB-V5",
                            "PASS" if ok else "FAIL",
                            f"textOverlay={ev['overlayAfterTextEnter']}, fileOverlay={ev['overlayAfterFileEnter']}, afterDrop={ev['overlayAfterDrop']}, loaded={ev['fileName']}",
                            ev,
                        )

                    # ---------------- UI-V1 ----------------
                    if should_run("UI-V1", only_set):
                        await cdp.eval(
                            """
                            (async () => {
                                const app = window.markScopeApp;
                                if (app.currentTheme !== 'dark') app.toggleTheme();
                                const md = ['# Fluent 2 Acrylic Check', '', '> Blockquote sample', '', '| Feature | Dark | Light |', '| :--- | :---: | :---: |', '| Acrylic | ::before | ::before |', '', '```python', 'print("hello world")', '```'].join('\\n');
                                app.loadDocument(md, 'ui_v1.md');
                                await new Promise(r => setTimeout(r, 600));
                                document.getElementById('ms-outline-dashes')?.dispatchEvent(new MouseEvent('mouseenter', {bubbles: true}));
                                document.getElementById('btn-pin-outline')?.click();
                                await new Promise(r => setTimeout(r, 400));
                                return true;
                            })()
                            """,
                            await_promise=True,
                        )
                        info = await cdp.eval(
                            """
                            (() => {
                                const pick = (sel) => {
                                    const el = document.querySelector(sel);
                                    if (!el) return null;
                                    const cs = getComputedStyle(el);
                                    const bef = getComputedStyle(el, '::before');
                                    return {
                                        hostBackdrop: cs.backdropFilter || cs.webkitBackdropFilter,
                                        beforeBackdrop: bef.backdropFilter || bef.webkitBackdropFilter,
                                        beforeBg: bef.backgroundColor
                                    };
                                };
                                return {
                                    toolbar: pick('.vditor-toolbar'),
                                    panel: pick('.ms-outline-panel'),
                                    dashes: pick('.ms-outline-dashes')
                                };
                            })()
                            """
                        )
                        dark_png = artifact_dir / "b5_dark_1440.png"
                        await cdp.screenshot(dark_png)
                        await cdp.eval("window.markScopeApp.toggleTheme()")
                        await asyncio.sleep(0.5)
                        light_png = artifact_dir / "b5_light_1440.png"
                        await cdp.screenshot(light_png)
                        # Unpin and return to dark
                        await cdp.eval(
                            """
                            (() => {
                                const pin = document.getElementById('btn-pin-outline');
                                if (pin && pin.classList.contains('pinned')) pin.click();
                                if (window.markScopeApp.currentTheme !== 'dark') window.markScopeApp.toggleTheme();
                            })()
                            """
                        )
                        await asyncio.sleep(0.3)
                        def decoupled(entry):
                            return bool(entry and entry["hostBackdrop"] in ("none", "", None) and "blur" in (entry["beforeBackdrop"] or ""))
                        ok = decoupled(info["toolbar"]) and decoupled(info["panel"])
                        record(
                            results,
                            "UI-V1",
                            "PASS" if ok else "FAIL",
                            f"toolbar={info['toolbar']}, panel={info['panel']}, dashes={info['dashes']}",
                            info,
                        )

                    # ---------------- UI-V2 ----------------
                    if should_run("UI-V2", only_set):
                        vp_results = []
                        for w, h in [(1024, 800), (768, 900), (390, 844)]:
                            await cdp.send(
                                "Emulation.setDeviceMetricsOverride",
                                {"width": w, "height": h, "deviceScaleFactor": 1, "mobile": w <= 420},
                            )
                            await asyncio.sleep(0.35)
                            m = await cdp.eval(
                                """
                                (() => {
                                    const left = document.querySelector('.header-left')?.getBoundingClientRect();
                                    const center = document.querySelector('.header-window-center');
                                    const centerDisplay = center ? getComputedStyle(center).display : 'none';
                                    const centerRect = centerDisplay !== 'none' ? center.getBoundingClientRect() : null;
                                    const right = document.querySelector('.header-right')?.getBoundingClientRect();
                                    const tb = document.querySelector('.vditor-toolbar')?.getBoundingClientRect();
                                    const sb = document.querySelector('.app-statusbar')?.getBoundingClientRect();
                                    const overlap = (a, b) => a && b && a.right > b.left + 1 && a.left < b.right - 1 && a.bottom > b.top + 1 && a.top < b.bottom - 1;
                                    return {
                                        innerWidth: window.innerWidth,
                                        docScrollWidth: document.documentElement.scrollWidth,
                                        centerDisplay,
                                        overlapLC: overlap(left, centerRect),
                                        overlapCR: overlap(centerRect, right),
                                        overlapLR: overlap(left, right),
                                        toolbarOverflowRight: tb ? tb.right > window.innerWidth + 1 : false,
                                        statusbarHeight: sb ? Math.round(sb.height) : 0
                                    };
                                })()
                                """
                            )
                            await cdp.screenshot(artifact_dir / f"b5_vp_{w}.png")
                            m["vp"] = f"{w}x{h}"
                            vp_results.append(m)
                        await cdp.send("Emulation.clearDeviceMetricsOverride")
                        await asyncio.sleep(0.25)
                        ok = all(
                            r["docScrollWidth"] <= r["innerWidth"] + 1
                            and not r["overlapLC"]
                            and not r["overlapCR"]
                            and not r["overlapLR"]
                            and not r["toolbarOverflowRight"]
                            and r["statusbarHeight"] <= 34
                            for r in vp_results
                        )
                        record(results, "UI-V2", "PASS" if ok else "FAIL", json.dumps(vp_results, ensure_ascii=False), {"viewports": vp_results})

                    # ---------------- UI-V3 ----------------
                    if should_run("UI-V3", only_set):
                        async def press_key(key, code=None, shift=False):
                            modifiers = 8 if shift else 0
                            vk_map = {"Tab": 9, "Enter": 13, "Escape": 27, " ": 32}
                            vk = vk_map.get(key, 0)
                            if key == "Enter":
                                await cdp.send(
                                    "Input.dispatchKeyEvent",
                                    {"type": "rawKeyDown", "key": "Enter", "code": "Enter", "windowsVirtualKeyCode": 13, "nativeVirtualKeyCode": 13, "modifiers": modifiers},
                                )
                                await cdp.send(
                                    "Input.dispatchKeyEvent",
                                    {"type": "char", "text": "\r", "unmodifiedText": "\r", "key": "Enter", "code": "Enter", "windowsVirtualKeyCode": 13, "modifiers": modifiers},
                                )
                                await cdp.send(
                                    "Input.dispatchKeyEvent",
                                    {"type": "keyUp", "key": "Enter", "code": "Enter", "windowsVirtualKeyCode": 13, "nativeVirtualKeyCode": 13, "modifiers": modifiers},
                                )
                            else:
                                await cdp.send(
                                    "Input.dispatchKeyEvent",
                                    {"type": "keyDown", "key": key, "code": code or key, "windowsVirtualKeyCode": vk, "modifiers": modifiers},
                                )
                                await cdp.send(
                                    "Input.dispatchKeyEvent",
                                    {"type": "keyUp", "key": key, "code": code or key, "windowsVirtualKeyCode": vk, "modifiers": modifiers},
                                )
                            await asyncio.sleep(0.08)

                        # Focus first header button and walk Tab
                        await cdp.eval("document.getElementById('btn-open-file').focus()")
                        await press_key("Tab", "Tab")
                        visited = []
                        outline_visible_count = 0
                        for _ in range(16):
                            st = await cdp.eval(
                                """
                                (() => {
                                    const el = document.activeElement;
                                    if (!el) return null;
                                    const cs = getComputedStyle(el);
                                    return {
                                        tag: el.tagName,
                                        id: el.id || '',
                                        cls: (el.className || '').toString().slice(0, 40),
                                        role: el.getAttribute('role') || '',
                                        outlineStyle: cs.outlineStyle,
                                        outlineWidth: cs.outlineWidth
                                    };
                                })()
                                """
                            )
                            visited.append(st)
                            if st and st["outlineStyle"] != "none" and st["outlineWidth"] != "0px":
                                outline_visible_count += 1
                            await press_key("Tab", "Tab")

                        # Test Export Dropdown keyboard Enter -> Escape
                        await cdp.eval("document.getElementById('btn-export-dropdown').focus()")
                        await press_key("Enter", "Enter")
                        menu_open = await cdp.eval("document.getElementById('export-menu').classList.contains('show')")
                        await press_key("Tab", "Tab")
                        first_menu_item = await cdp.eval("document.activeElement?.getAttribute('role') + ':' + document.activeElement?.id")
                        await press_key("Escape", "Escape")
                        menu_closed = await cdp.eval("!document.getElementById('export-menu').classList.contains('show')")

                        # Test Diagnostics Modal keyboard Enter -> Escape
                        await cdp.eval("document.getElementById('stat-app-version').focus()")
                        await press_key("Enter", "Enter")
                        diag_open = await cdp.eval("document.getElementById('ms-diag-backdrop').classList.contains('show')")
                        await press_key("Escape", "Escape")
                        diag_closed = await cdp.eval("!document.getElementById('ms-diag-backdrop').classList.contains('show')")

                        # Verify Shift+Tab moves backward without trap
                        await cdp.eval("document.getElementById('btn-save-as').focus()")
                        before_shift = await cdp.eval("document.activeElement.id")
                        await press_key("Tab", "Tab", shift=True)
                        after_shift = await cdp.eval("document.activeElement.id")

                        ok = (
                            menu_open
                            and menu_closed
                            and first_menu_item.startswith("menuitem:")
                            and diag_open
                            and diag_closed
                            and after_shift != before_shift
                            and outline_visible_count >= 5
                        )
                        record(
                            results,
                            "UI-V3",
                            "PASS" if ok else "FAIL",
                            f"visited={len(visited)}, focusRings={outline_visible_count}, menu={menu_open}->{menu_closed} ({first_menu_item}), diag={diag_open}->{diag_closed}, shiftTab={before_shift}->{after_shift}",
                            {"visited": visited[:10]},
                        )

                    # ---------------- UI-V4 ----------------
                    if should_run("UI-V4", only_set):
                        sample_md = "\n".join([
                            "# Heading 1 Title",
                            "## Heading 2 Subtitle",
                            "",
                            "Normal body paragraph with `inline_code()` sample.",
                            "",
                            "> Blockquote text with emphasis.",
                            "",
                            "```python",
                            "def greet(name):",
                            "    return f'Hello, {name}'",
                            "```",
                            "",
                            "| Column A | Column B |",
                            "| :--- | :--- |",
                            "| Cell value 1 | Cell value 2 |",
                        ])
                        await cdp.eval(f"window.markScopeApp.loadDocument({json.dumps(sample_md)}, 'contrast_v4.md')")
                        await asyncio.sleep(0.6)
                        contrast_js = """
                        (() => {
                            const parseRgba = (str) => {
                                const m = (str || '').match(/rgba?\\((\\d+),\\s*(\\d+),\\s*(\\d+)(?:,\\s*([\\d.]+))?\\)/);
                                if (!m) return null;
                                return [Number(m[1]), Number(m[2]), Number(m[3]), m[4] === undefined ? 1 : Number(m[4])];
                            };
                            const blend = (top, bot) => {
                                const a = top[3];
                                return [
                                    Math.round(top[0] * a + bot[0] * (1 - a)),
                                    Math.round(top[1] * a + bot[1] * (1 - a)),
                                    Math.round(top[2] * a + bot[2] * (1 - a)),
                                    1
                                ];
                            };
                            const getEffBg = (el) => {
                                const layers = [];
                                let cur = el;
                                while (cur && cur.nodeType === 1) {
                                    const c = parseRgba(getComputedStyle(cur).backgroundColor);
                                    if (c && c[3] > 0) layers.push(c);
                                    cur = cur.parentElement;
                                }
                                let acc = [255, 255, 255, 1];
                                for (let i = layers.length - 1; i >= 0; i--) acc = blend(layers[i], acc);
                                return acc;
                            };
                            const relLum = ([r, g, b]) => {
                                const f = v => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); };
                                return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b);
                            };
                            const ratio = (c1, c2) => {
                                const l1 = relLum(c1), l2 = relLum(c2);
                                return Math.round(((Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05)) * 100) / 100;
                            };
                            const selectors = [
                                ['h1', '.vditor-reset h1'],
                                ['h2', '.vditor-reset h2'],
                                ['p', '.vditor-reset p'],
                                ['blockquote', '.vditor-reset blockquote'],
                                ['inline-code', '.vditor-reset code:not(.hljs):not([class*="language-"])'],
                                ['code-block', '.vditor-reset pre:not(.vditor-ir__marker--pre) code'],
                                ['th', '.vditor-reset table th'],
                                ['td', '.vditor-reset table td'],
                            ];
                            return selectors.map(([label, sel]) => {
                                const el = document.querySelector(sel);
                                if (!el) return { label, found: false };
                                const fgRaw = parseRgba(getComputedStyle(el).color);
                                const bg = getEffBg(el);
                                const fg = fgRaw ? blend(fgRaw, bg) : [0,0,0,1];
                                return {
                                    label,
                                    found: true,
                                    fg: `rgb(${fg[0]},${fg[1]},${fg[2]})`,
                                    bg: `rgb(${bg[0]},${bg[1]},${bg[2]})`,
                                    ratio: ratio(fg, bg)
                                };
                            });
                        })()
                        """
                        if await cdp.eval("window.markScopeApp.currentTheme !== 'dark'"):
                            await cdp.eval("window.markScopeApp.toggleTheme()")
                            await asyncio.sleep(0.5)
                        dark_rows = await cdp.eval(contrast_js)
                        await cdp.eval("window.markScopeApp.toggleTheme()")
                        await asyncio.sleep(0.7)
                        light_rows = await cdp.eval(contrast_js)
                        await cdp.eval("window.markScopeApp.toggleTheme()")
                        await asyncio.sleep(0.4)

                        fails = []
                        for theme_name, rows in (("dark", dark_rows), ("light", light_rows)):
                            for r in rows:
                                if r.get("found") and r["ratio"] < 4.5:
                                    fails.append(f"{theme_name}:{r['label']}={r['ratio']}")
                        record(
                            results,
                            "UI-V4",
                            "PASS" if not fails else "FAIL",
                            f"fails={fails if fails else 'none'}",
                            {"dark": dark_rows, "light": light_rows, "fails": fails},
                        )

                finally:
                    await cdp.close()
    finally:
        shutil.rmtree(download_dir, ignore_errors=True)


async def run_heavy_layout_checks(artifact_dir, only_set, results):
    """Runs UI-V6, UI-V5, and ROB-V1 in a fresh BrowserSession to avoid compositor stalls."""
    heavy_items = {"UI-V6", "UI-V5", "ROB-V1"}
    if only_set and not (only_set & heavy_items):
        return
    with BrowserSession(window_size="1440,900", start_url=HTML_URI) as sess:
        ws_url = sess.wait_for_ws_url()
        async with websockets.connect(ws_url, max_size=32 * 1024 * 1024) as ws:
            cdp = CDPClient(ws)
            try:
                await cdp.send("Page.enable")
                await cdp.send("Runtime.enable")
                await cdp.wait_ready()
                await asyncio.sleep(0.5)

                # ---------------- UI-V6 (run before UI-V5 printToPDF to avoid Edge screenshot timeout) ----------------
                if should_run("UI-V6", only_set):
                    long_table_md = [
                        "# Table Floating Pill Positioning",
                        "",
                        "| Col 1 | Col 2 | Col 3 |",
                        "| :--- | :--- | :--- |",
                    ] + [f"| Row {i} | Description text for row {i} | Value {i} |" for i in range(1, 35)]
                    long_table_md.append("")
                    long_table_md.append("Tail paragraph " * 20)
                    await cdp.eval(f"window.markScopeApp.loadDocument({json.dumps(chr(10).join(long_table_md))}, 'pill_v6.md')")
                    await asyncio.sleep(0.6)

                    # Position 1: table near top (rect.top < 80)
                    top_check = await cdp.eval(
                        """
                        (async () => {
                            const scroller = document.querySelector('.vditor-ir .vditor-reset') || document.querySelector('.vditor-ir');
                            const table = document.querySelector('#vditor-container table');
                            if (!scroller || !table) return null;
                            scroller.scrollTop = 0;
                            await new Promise(r => setTimeout(r, 150));
                            const delta = table.getBoundingClientRect().top - 40;
                            scroller.scrollTop += delta;
                            await new Promise(r => setTimeout(r, 200));
                            window.markScopeApp.tableManager.showFloatingPillForTable(table);
                            await new Promise(r => setTimeout(r, 100));
                            const pill = document.getElementById('ms-table-floating-pill').getBoundingClientRect();
                            const header = document.querySelector('.app-header').getBoundingClientRect();
                            const tb = document.querySelector('.vditor-toolbar')?.getBoundingClientRect();
                            const tr = table.getBoundingClientRect();
                            const overlap = (a, b) => a && b && a.right > b.left && a.left < b.right && a.bottom > b.top && a.top < b.bottom;
                            return {
                                tableTop: Math.round(tr.top),
                                pillTop: Math.round(pill.top),
                                pillBottom: Math.round(pill.bottom),
                                pillLeft: Math.round(pill.left),
                                pillRight: Math.round(pill.right),
                                tableRight: Math.round(tr.right),
                                headerBottom: Math.round(header.bottom),
                                toolbarBottom: tb ? Math.round(tb.bottom) : 0,
                                overlapsHeader: overlap(pill, header),
                                overlapsToolbar: overlap(pill, tb),
                                scrollTop: Math.round(scroller.scrollTop)
                            };
                        })()
                        """,
                        await_promise=True,
                    )
                    await cdp.screenshot(artifact_dir / "b5_table_pill_top.png")

                    # Position 2: table mid-viewport
                    mid_check = await cdp.eval(
                        """
                        (async () => {
                            const scroller = document.querySelector('.vditor-ir .vditor-reset') || document.querySelector('.vditor-ir');
                            const table = document.querySelector('#vditor-container table');
                            if (!scroller || !table) return null;
                            scroller.scrollTop = 0;
                            await new Promise(r => setTimeout(r, 150));
                            const delta = table.getBoundingClientRect().top - 260;
                            scroller.scrollTop += delta;
                            await new Promise(r => setTimeout(r, 200));
                            window.markScopeApp.tableManager.showFloatingPillForTable(table);
                            await new Promise(r => setTimeout(r, 100));
                            const pill = document.getElementById('ms-table-floating-pill').getBoundingClientRect();
                            const header = document.querySelector('.app-header').getBoundingClientRect();
                            const tb = document.querySelector('.vditor-toolbar')?.getBoundingClientRect();
                            const tr = table.getBoundingClientRect();
                            const overlap = (a, b) => a && b && a.right > b.left && a.left < b.right && a.bottom > b.top && a.top < b.bottom;
                            return {
                                tableTop: Math.round(tr.top),
                                pillTop: Math.round(pill.top),
                                pillBottom: Math.round(pill.bottom),
                                pillLeft: Math.round(pill.left),
                                pillRight: Math.round(pill.right),
                                tableRight: Math.round(tr.right),
                                headerBottom: Math.round(header.bottom),
                                toolbarBottom: tb ? Math.round(tb.bottom) : 0,
                                overlapsHeader: overlap(pill, header),
                                overlapsToolbar: overlap(pill, tb),
                                scrollTop: Math.round(scroller.scrollTop)
                            };
                        })()
                        """,
                        await_promise=True,
                    )
                    await cdp.screenshot(artifact_dir / "b5_table_pill_mid.png")
                    ok = bool(
                        top_check
                        and mid_check
                        and not top_check["overlapsHeader"]
                        and not top_check["overlapsToolbar"]
                        and not mid_check["overlapsHeader"]
                        and not mid_check["overlapsToolbar"]
                    )
                    record(
                        results,
                        "UI-V6",
                        "PASS" if ok else "FAIL",
                        f"top={top_check}, mid={mid_check}",
                        {"top": top_check, "mid": mid_check},
                    )

                # ---------------- UI-V5 ----------------
                if should_run("UI-V5", only_set):
                    if await cdp.eval("window.markScopeApp.currentTheme !== 'dark'"):
                        await cdp.eval("window.markScopeApp.toggleTheme()")
                        await asyncio.sleep(0.4)
                    long_md_parts = [
                        "# Mark Scope Multi-Page Print Report",
                        "",
                        "> Executive blockquote verified for print readability.",
                        "",
                        "```python",
                        "def calculate_efficiency(energy_out, energy_in):",
                        "    return round((energy_out / energy_in) * 100, 2)",
                        "```",
                        "",
                        "| Module | Status | Notes |",
                        "| :--- | :---: | :--- |",
                        "| Parser | OK | Offline Lute engine |",
                        "| Renderer | OK | KaTeX + Mermaid |",
                        "",
                    ]
                    for i in range(1, 36):
                        long_md_parts.append(f"## Section {i}: Engineering Verification")
                        long_md_parts.append(
                            f"Paragraph {i} verifying dark-theme-to-light-paper print styling, inline `code_token_{i}`, and multi-page pagination without overflow clipping. " * 3
                        )
                        long_md_parts.append("")
                    await cdp.eval(f"window.markScopeApp.loadDocument({json.dumps(chr(10).join(long_md_parts))}, 'print_v5.md')")
                    await asyncio.sleep(0.7)

                    # Inspect computed print styles under emulated print media
                    await cdp.send("Emulation.setEmulatedMedia", {"media": "print"})
                    await asyncio.sleep(0.3)
                    print_probe = await cdp.eval(
                        """
                        (() => {
                            const info = (sel) => {
                                const el = document.querySelector(sel);
                                if (!el) return null;
                                const cs = getComputedStyle(el);
                                return { display: cs.display, color: cs.color, bg: cs.backgroundColor, overflow: cs.overflow };
                            };
                            return {
                                body: info('body'),
                                reset: info('.vditor-reset'),
                                p: info('.vditor-reset p'),
                                h1: info('.vditor-reset h1'),
                                blockquote: info('.vditor-reset blockquote'),
                                pre: info('.vditor-reset pre:not(.vditor-ir__marker--pre)'),
                                code: info('.vditor-reset pre:not(.vditor-ir__marker--pre) code'),
                                inlineCode: info('.vditor-reset p code'),
                                th: info('.vditor-reset table th'),
                                td: info('.vditor-reset table td'),
                                header: info('.app-header'),
                                toast: info('.toast-container'),
                                pill: info('.ms-table-floating-pill'),
                                irReset: info('.vditor-ir .vditor-reset')
                            };
                        })()
                        """
                    )
                    pdf_res = await cdp.send(
                        "Page.printToPDF",
                        {
                            "printBackground": True,
                            "preferCSSPageSize": False,
                            "paperWidth": 8.27,
                            "paperHeight": 11.69,
                        },
                        timeout=30.0,
                    )
                    await cdp.send("Emulation.setEmulatedMedia", {"media": "screen"})
                    pdf_bytes = base64.b64decode(pdf_res["result"]["data"])
                    pdf_path = artifact_dir / "b5_dark_export.pdf"
                    pdf_path.write_bytes(pdf_bytes)
                    page_count = pdf_bytes.count(b"/Type /Page\n") + pdf_bytes.count(b"/Type /Page ")
                    if page_count == 0:
                        page_count = pdf_bytes.count(b"/Type/Page")
                    # Check overlays hidden, white bg, dark text on p/table/blockquote/pre
                    hidden_ok = (
                        print_probe["header"]["display"] == "none"
                        and print_probe["toast"]["display"] == "none"
                        and print_probe["pill"]["display"] == "none"
                    )
                    bg_white = print_probe["body"]["bg"] == "rgb(255, 255, 255)"
                    dark_text_ok = (
                        print_probe["p"]["color"] == "rgb(15, 23, 42)"
                        and print_probe["td"]["color"] == "rgb(15, 23, 42)"
                        and print_probe["td"]["bg"] == "rgb(255, 255, 255)"
                        and print_probe["th"]["bg"] == "rgb(241, 245, 249)"
                        and print_probe["pre"]["bg"] == "rgb(241, 245, 249)"
                        and print_probe["code"]["color"] == "rgb(15, 23, 42)"
                        and print_probe["irReset"]["overflow"] == "visible"
                    )
                    ok = hidden_ok and bg_white and dark_text_ok and len(pdf_bytes) > 10000 and page_count >= 2
                    record(
                        results,
                        "UI-V5",
                        "PASS" if ok else "FAIL",
                        f"pdfBytes={len(pdf_bytes)}, estPages={page_count}, hiddenOverlays={hidden_ok}, whiteBg={bg_white}, darkTextOk={dark_text_ok}, pColor={print_probe['p']['color']}, tdBg={print_probe['td']['bg']}, preBg={print_probe['pre']['bg']}",
                        {"pdf_path": str(pdf_path), "est_pages": page_count, "print_probe": print_probe},
                    )

                # ---------------- ROB-V1 (run last on this page due to 6MB load) ----------------
                if should_run("ROB-V1", only_set):
                    t0 = time.time()
                    ev = await cdp.eval(
                        """
                        (async () => {
                            localStorage.clear();
                            const line = 'Mark Scope 6MB stress test paragraph content 0123456789abcdef. ';
                            const big = '# Stress 6MB\\n\\n' + line.repeat(95000); // ~6.17 MB
                            const tStart = performance.now();
                            window.markScopeApp.loadDocument(big, 'stress_6mb.md');
                            const loadMs = Math.round(performance.now() - tStart);
                            window.markScopeApp.draftManager.flushDraft(big);
                            await new Promise(r => setTimeout(r, 300));
                            const storageAvailable = window.markScopeApp.draftManager.storageAvailable;
                            const saveStatus = document.getElementById('stat-save-status')?.textContent?.trim();
                            const toasts = Array.from(document.querySelectorAll('.toast-item')).map(t => t.textContent);
                            const appAlive = !!window.markScopeApp.getContent && window.markScopeApp.getContent().length > 1000000;
                            // cleanup
                            localStorage.clear();
                            window.markScopeApp.loadDocument('# Restored\\n', 'small.md');
                            return {
                                byteLen: big.length,
                                loadMs,
                                storageAvailable,
                                saveStatus,
                                quotaToastShown: toasts.some(t => t.includes('草稿缓存不可用') || t.includes('配额')),
                                appAlive
                            };
                        })()
                        """,
                        await_promise=True,
                        timeout=60.0,
                    )
                    wall_s = round(time.time() - t0, 2)
                    ok = ev["appAlive"] and (not ev["storageAvailable"]) and ev["quotaToastShown"]
                    record(
                        results,
                        "ROB-V1",
                        "PASS" if ok else "FAIL",
                        f"bytes={ev['byteLen']}, loadMs={ev['loadMs']}, wall={wall_s}s, storageAvail={ev['storageAvailable']}, status='{ev['saveStatus']}', quotaToast={ev['quotaToastShown']}",
                        ev,
                    )
            finally:
                await cdp.close()


async def run_rob_v6(only_set, results):
    """ROB-V6: Mock launchQueue opening file B after file A, verify Ctrl+S writes only B."""
    if not should_run("ROB-V6", only_set):
        return
    with BrowserSession(window_size="1280,850", start_url="about:blank") as sess:
        ws_url = sess.wait_for_ws_url()
        async with websockets.connect(ws_url, max_size=16 * 1024 * 1024) as ws:
            cdp = CDPClient(ws)
            try:
                await cdp.send("Page.enable")
                await cdp.send("Runtime.enable")
                await cdp.send(
                    "Page.addScriptToEvaluateOnNewDocument",
                    {
                        "source": """
                        window.__writesA = [];
                        window.__writesB = [];
                        window.__makeHandle = (name, content, logArr) => ({
                            name,
                            getFile: async () => new File([content], name, { type: 'text/markdown' }),
                            createWritable: async () => ({
                                write: async (data) => { logArr.push(data); },
                                close: async () => {}
                            })
                        });
                        window.__handleA = window.__makeHandle('fileA.md', '# File A\\nOriginal A', window.__writesA);
                        window.__handleB = window.__makeHandle('fileB.md', '# File B\\nOriginal B', window.__writesB);
                        window.showOpenFilePicker = async () => [window.__handleA];
                        class FakeLaunchParams {}
                        FakeLaunchParams.prototype.files = [];
                        Object.defineProperty(window, 'LaunchParams', { value: FakeLaunchParams, configurable: true, writable: true });
                        window.__launchConsumer = null;
                        Object.defineProperty(window, 'launchQueue', {
                            value: { setConsumer: (fn) => { window.__launchConsumer = fn; } },
                            configurable: true,
                            writable: true
                        });
                        """
                    },
                )
                await cdp.send("Page.navigate", {"url": HTML_URI})
                await cdp.wait_ready()
                ev = await cdp.eval(
                    """
                    (async () => {
                        const app = window.markScopeApp;
                        await app.fileIO.openFile(); // Opens A
                        const afterA = app.currentFileName;
                        if (typeof window.__launchConsumer === 'function') {
                            await window.__launchConsumer({ files: [window.__handleB] });
                        }
                        const afterB = app.currentFileName;
                        app.vditor.setValue('# File B\\nEdited B');
                        await app.fileIO.saveFile();
                        return {
                            hasConsumer: typeof window.__launchConsumer === 'function',
                            afterA,
                            afterB,
                            writesA: window.__writesA.length,
                            writesB: window.__writesB.length,
                            savedB: window.__writesB[0] || ''
                        };
                    })()
                    """,
                    await_promise=True,
                )
                ok = (
                    ev["hasConsumer"]
                    and ev["afterA"] == "fileA.md"
                    and ev["afterB"] == "fileB.md"
                    and ev["writesA"] == 0
                    and ev["writesB"] == 1
                    and "Edited B" in ev["savedB"]
                )
                record(
                    results,
                    "ROB-V6",
                    "PASS" if ok else "FAIL",
                    f"afterA={ev['afterA']}, afterB={ev['afterB']}, writesA={ev['writesA']}, writesB={ev['writesB']}",
                    ev,
                )
            finally:
                await cdp.close()


async def run_bld_v1_and_v2(only_set, results):
    """BLD-V1 (SW hot-upgrade + offline reload) and BLD-V2 (manifest checks on both entry points)."""
    if should_run("BLD-V2", only_set):
        server, port = start_static_server(ROOT_DIR)
        try:
            with BrowserSession(window_size="1280,850", start_url="about:blank") as sess:
                ws_url = sess.wait_for_ws_url()
                async with websockets.connect(ws_url, max_size=16 * 1024 * 1024) as ws:
                    cdp = CDPClient(ws)
                    try:
                        await cdp.send("Page.enable")
                        await cdp.send("Runtime.enable")
                        entries = [
                            f"http://127.0.0.1:{port}/index.html",
                            f"http://127.0.0.1:{port}/Deliverables/MarkScope.html",
                        ]
                        entry_reports = []
                        all_ok = True
                        for url in entries:
                            await cdp.send("Page.navigate", {"url": url})
                            await asyncio.sleep(1.0)
                            res = await cdp.send("Page.getAppManifest")
                            mr = res.get("result", {})
                            errors = mr.get("errors", [])
                            raw = mr.get("data", "")
                            parsed = json.loads(raw) if raw else {}
                            base_url = mr.get("url", url)
                            from urllib.parse import urljoin
                            check_urls = []
                            if parsed.get("start_url"):
                                check_urls.append(urljoin(base_url, parsed["start_url"]))
                            for ic in parsed.get("icons", []):
                                check_urls.append(urljoin(base_url, ic["src"]))
                            for fh in parsed.get("file_handlers", []):
                                if fh.get("action"):
                                    check_urls.append(urljoin(base_url, fh["action"]))
                            url_statuses = {}
                            for cu in check_urls:
                                try:
                                    with urllib.request.urlopen(cu, timeout=5) as r:
                                        url_statuses[cu] = r.status
                                except Exception as e:
                                    url_statuses[cu] = str(e)
                            ok_entry = len(errors) == 0 and bool(parsed) and all(v == 200 for v in url_statuses.values())
                            all_ok = all_ok and ok_entry
                            entry_reports.append({
                                "entry": url,
                                "manifest_url": base_url,
                                "errors": errors,
                                "statuses": url_statuses,
                            })
                        record(
                            results,
                            "BLD-V2",
                            "PASS" if all_ok else "FAIL",
                            f"entries={len(entry_reports)}, allOk={all_ok}",
                            {"entries": entry_reports},
                        )
                    finally:
                        await cdp.close()
        finally:
            server.shutdown()
            server.server_close()

    if should_run("BLD-V1", only_set):
        sw_tmp = pathlib.Path(tempfile.mkdtemp(prefix="markscope_sw_"))
        try:
            # Copy exact production sw.js, manifest, icons, favicon, index.html
            shutil.copy2(ROOT_DIR / "sw.js", sw_tmp / "sw.js")
            shutil.copy2(ROOT_DIR / "manifest.json", sw_tmp / "manifest.json")
            shutil.copy2(ROOT_DIR / "favicon.ico", sw_tmp / "favicon.ico")
            shutil.copy2(ROOT_DIR / "index.html", sw_tmp / "index.html")
            shutil.copytree(ROOT_DIR / "assets", sw_tmp / "assets")
            (sw_tmp / "Deliverables").mkdir()
            (sw_tmp / "Deliverables" / "manifest.json").write_bytes((ROOT_DIR / "Deliverables" / "manifest.json").read_bytes())
            target_html = sw_tmp / "Deliverables" / "MarkScope.html"
            target_html.write_text(
                "<!doctype html><html><head><title>SW Test</title></head>"
                "<body><div id='ver'>V1</div><script>navigator.serviceWorker.register('../sw.js');</script></body></html>",
                encoding="utf-8",
            )
            server, port = start_static_server(sw_tmp)
            try:
                url = f"http://127.0.0.1:{port}/Deliverables/MarkScope.html"
                with BrowserSession(window_size="1024,768", start_url=url) as sess:
                    ws_url = sess.wait_for_ws_url()
                    async with websockets.connect(ws_url, max_size=16 * 1024 * 1024) as ws:
                        cdp = CDPClient(ws)
                        try:
                            await cdp.send("Page.enable")
                            await cdp.send("Runtime.enable")
                            await cdp.send("Network.enable")
                            await asyncio.sleep(1.5)
                            v1 = await cdp.eval("document.getElementById('ver')?.textContent")
                            # Ensure SW controls client
                            await cdp.send("Page.reload", {"ignoreCache": False})
                            await asyncio.sleep(1.0)
                            controlled = await cdp.eval("!!(navigator.serviceWorker && navigator.serviceWorker.controller)")
                            # Replace server file with V2 (same sw.js!)
                            target_html.write_text(
                                "<!doctype html><html><head><title>SW Test</title></head>"
                                "<body><div id='ver'>V2</div><script>navigator.serviceWorker.register('../sw.js');</script></body></html>",
                                encoding="utf-8",
                            )
                            await cdp.send("Page.reload", {"ignoreCache": False})
                            await asyncio.sleep(1.0)
                            v2_online = await cdp.eval("document.getElementById('ver')?.textContent")

                            # Now simulate offline
                            await cdp.send(
                                "Network.emulateNetworkConditions",
                                {"offline": True, "latency": 0, "downloadThroughput": 0, "uploadThroughput": 0},
                            )
                            await cdp.send("Page.reload", {"ignoreCache": False})
                            await asyncio.sleep(1.2)
                            v2_offline = await cdp.eval("document.getElementById('ver')?.textContent")
                            await cdp.send(
                                "Network.emulateNetworkConditions",
                                {"offline": False, "latency": 0, "downloadThroughput": -1, "uploadThroughput": -1},
                            )
                            ok = controlled and v1 == "V1" and v2_online == "V2" and v2_offline == "V2"
                            record(
                                results,
                                "BLD-V1",
                                "PASS" if ok else "FAIL",
                                f"controlled={controlled}, v1={v1}, v2_online={v2_online}, v2_offline={v2_offline}",
                                {"controlled": controlled, "v1": v1, "v2_online": v2_online, "v2_offline": v2_offline},
                            )
                        finally:
                            await cdp.close()
            finally:
                server.shutdown()
                server.server_close()
        finally:
            shutil.rmtree(sw_tmp, ignore_errors=True)


def run_bld_v4(artifact_dir, only_set, results):
    if not should_run("BLD-V4", only_set):
        return
    ff = find_firefox()
    if not ff:
        record(results, "BLD-V4", "SKIP", "Firefox not installed; Safari requires macOS manual check")
        return
    ver_proc = subprocess.run([ff, "--version"], capture_output=True, text=True, timeout=10)
    ff_version = (ver_proc.stdout or ver_proc.stderr).strip()
    shot_path = artifact_dir / "b5_firefox_157.png"
    if shot_path.exists():
        shot_path.unlink()
    proc = subprocess.run(
        [ff, "--headless", "--window-size=1280,850", f"--screenshot={shot_path}", HTML_URI],
        capture_output=True,
        text=True,
        timeout=40,
    )
    exists = shot_path.exists()
    sz = shot_path.stat().st_size if exists else 0
    ok = proc.returncode == 0 and exists and sz > 10000
    record(
        results,
        "BLD-V4",
        "PASS" if ok else "FAIL",
        f"{ff_version}, rc={proc.returncode}, screenshotBytes={sz} (Safari remains macOS manual item)",
        {"firefox_version": ff_version, "screenshot": str(shot_path), "bytes": sz},
    )


def run_bld_v5(only_set, results):
    if not should_run("BLD-V5", only_set):
        return
    before_hash = sha256_file(HTML_PATH)
    proc = subprocess.run(
        [sys.executable, str(PROJECT_DIR / "build_mark_scope.py")],
        cwd=str(ROOT_DIR),
        capture_output=True,
        text=True,
        timeout=60,
    )
    after_hash = sha256_file(HTML_PATH)
    sha_file_text = (ROOT_DIR / "Deliverables" / "MarkScope.html.sha256").read_text(encoding="utf-8").strip()
    sha_file_hash = sha_file_text.split()[0] if sha_file_text else ""
    ok = proc.returncode == 0 and before_hash == after_hash and after_hash == sha_file_hash
    record(
        results,
        "BLD-V5",
        "PASS" if ok else "FAIL",
        f"rc={proc.returncode}, before==after={before_hash == after_hash}, matchesShaFile={after_hash == sha_file_hash}, sha256={after_hash[:16]}...",
        {"before": before_hash, "after": after_hash, "sha_file": sha_file_hash},
    )


async def main_async(args):
    artifact_dir = pathlib.Path(args.artifact_dir).resolve() if args.artifact_dir else pathlib.Path(tempfile.mkdtemp(prefix="markscope_b5_"))
    artifact_dir.mkdir(parents=True, exist_ok=True)
    only_set = {s.strip().upper() for s in args.only.split(",") if s.strip()} if args.only else set()
    results = {}

    file_items = {
        "SEC-V1", "SEC-V2", "SEC-V3", "SEC-V4", "SEC-V5",
        "ROB-V2", "ROB-V3", "ROB-V4", "ROB-V5",
        "UI-V1", "UI-V2", "UI-V3", "UI-V4",
        "BLD-V3",
    }
    if not only_set or (only_set & file_items):
        await run_group_file_checks(artifact_dir, only_set, results)
    await run_heavy_layout_checks(artifact_dir, only_set, results)
    await run_rob_v6(only_set, results)
    await run_bld_v1_and_v2(only_set, results)
    run_bld_v4(artifact_dir, only_set, results)
    run_bld_v5(only_set, results)

    report_path = artifact_dir / "b5_matrix_results.json"
    report_path.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")

    passed = sum(1 for v in results.values() if v["status"] == "PASS")
    failed = sum(1 for v in results.values() if v["status"] == "FAIL")
    skipped = sum(1 for v in results.values() if v["status"] == "SKIP")
    print(f"\nSUMMARY: PASS={passed} FAIL={failed} SKIP={skipped} TOTAL={len(results)}")
    print(f"REPORT: {report_path}")
    return 0 if failed == 0 else 1


def main():
    parser = argparse.ArgumentParser(description="Mark Scope Batch 5 Runtime Verification Matrix")
    parser.add_argument("--artifact-dir", default="", help="Directory for screenshots, PDF, and JSON report")
    parser.add_argument("--only", default="", help="Comma-separated item IDs to run (e.g. UI-V5,UI-V6)")
    args = parser.parse_args()
    sys.exit(asyncio.run(main_async(args)))


if __name__ == "__main__":
    main()
