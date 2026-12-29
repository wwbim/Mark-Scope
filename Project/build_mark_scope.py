# -*- coding: utf-8 -*-
r"""
=============================================================================
Mark Scope - Standalone Single-File Offline Builder
=============================================================================
Compiles all HTML, CSS, JS and offline third-party libraries (Vditor, Lute,
KaTeX, Mermaid, Highlight.js, Ant Icons) into a single 100% self-contained
offline executable HTML file:
  - Deliverables/MarkScope.html
  - Deliverables/index.html (mirror entry)
Author: WWBIM / Mark Scope Team
"""
import argparse
import base64
import hashlib
import json
import os
import re
import shutil
import sys
import time

if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SRC_DIR = os.path.join(BASE_DIR, "src")
LIBS_DIR = os.path.join(BASE_DIR, "libs", "vditor")
ROOT_DIR = os.path.dirname(BASE_DIR)
DELIVERABLES_DIR = os.path.join(ROOT_DIR, "Deliverables")

def read_text(path):
    with open(path, "r", encoding="utf-8", errors="strict") as f:
        return f.read()

def read_binary_b64(path):
    with open(path, "rb") as f:
        return base64.b64encode(f.read()).decode("ascii")

def read_version(cli_version=None):
    if cli_version:
        return cli_version.strip()
    version_path = os.path.join(BASE_DIR, "VERSION")
    if os.path.exists(version_path):
        ver = read_text(version_path).strip()
        if ver:
            return ver
    return "v1.0.0"

def safe_script(js_content):
    """
    Prevents browser HTML parser from prematurely closing script tags or
    entering script-data-double-escaped state when JS contains '</script'
    or literal '<!--'.
    """
    escaped = re.sub(r'</script', r'<\/script', js_content, flags=re.IGNORECASE)
    escaped = escaped.replace('<!--', r'\x3c!--')
    return escaped

def safe_style(css_content):
    """
    Prevents browser HTML parser from prematurely closing style tags
    when CSS contains literal '</style'.
    """
    return re.sub(r'</style', r'<\/style', css_content, flags=re.IGNORECASE)

def build_third_party_banner():
    return (
        "<!--\n"
        "  Mark Scope - Third-Party Open-Source Notices\n"
        "  Full license texts are distributed in THIRD_PARTY_NOTICES.md:\n"
        "  - Vditor 3.11.3 (MIT License) Copyright (c) 2018-present B3log\n"
        "  - Lute (go1.21.13 build, Apache License 2.0) Copyright (c) 2019-present B3log\n"
        "  - Highlight.js 11.7.0 (BSD-3-Clause) Copyright (c) 2006 Ivan Sagalaev\n"
        "  - KaTeX 0.16.9 (MIT License) Copyright (c) 2013-2020 Khan Academy and contributors\n"
        "  - Mermaid 11.16.1 (MIT License) Copyright (c) 2014-2022 Knut Sveidqvist\n"
        "  - Ant Design Icons (MIT License) Copyright (c) 2015-present Alipay / Ant Design\n"
        "  Modifications: transport-level </script, <!--, </style escaping, KaTeX woff2-only inlining,\n"
        "  theme-scoped highlight/content-theme CSS, strict Mermaid securityLevel, zero-CDN config.\n"
        "-->"
    )

def scope_css_rules(css_text, scope_prefix):
    """
    Prefixes top-level CSS selectors with a theme scope (e.g. 'body.theme-dark')
    so dark and light stylesheets can coexist inline with zero network swaps.
    """
    text = re.sub(r'/\*[\s\S]*?\*/', '', css_text)
    out = []
    i = 0
    n = len(text)

    while i < n:
        while i < n and text[i].isspace():
            i += 1
        if i >= n:
            break

        brace_idx = text.find('{', i)
        if brace_idx == -1:
            tail = text[i:].strip()
            if tail:
                out.append(tail)
            break

        selector_part = text[i:brace_idx].strip()

        # Find matching closing brace accounting for nested blocks
        depth = 1
        j = brace_idx + 1
        while j < n and depth > 0:
            if text[j] == '{':
                depth += 1
            elif text[j] == '}':
                depth -= 1
            j += 1

        block_body = text[brace_idx + 1:j - 1]
        i = j

        if not selector_part:
            continue

        if selector_part.startswith('@'):
            lower = selector_part.lower()
            if lower.startswith('@media') or lower.startswith('@supports') or lower.startswith('@layer'):
                out.append(f"{selector_part} {{{scope_css_rules(block_body, scope_prefix)}}}")
            else:
                out.append(f"{selector_part} {{{block_body}}}")
            continue

        scoped_selectors = []
        for sel in selector_part.split(','):
            s = sel.strip()
            if not s:
                continue
            if s.startswith(scope_prefix):
                scoped_selectors.append(s)
            elif s in ('html', 'body', ':root'):
                scoped_selectors.append(scope_prefix)
            else:
                scoped_selectors.append(f"{scope_prefix} {s}")

        if scoped_selectors:
            out.append(f"{', '.join(scoped_selectors)} {{{block_body}}}")

    return '\n'.join(out)

def build_katex_css_with_fonts():
    """
    Inlines all KaTeX .woff2 fonts as Base64 data URIs so that math
    rendering works 100% offline with zero missing glyphs.
    """
    css_path = os.path.join(LIBS_DIR, "js", "katex", "katex.min.css")
    css = read_text(css_path)
    fonts_dir = os.path.join(LIBS_DIR, "js", "katex", "fonts")

    def replace_font(match):
        font_file = match.group(1)
        if font_file.endswith(".woff2"):
            full_font_path = os.path.join(fonts_dir, font_file)
            if os.path.exists(full_font_path):
                b64 = read_binary_b64(full_font_path)
                return f"url('data:font/woff2;base64,{b64}')"
        return match.group(0)

    css_embedded = re.sub(r'url\(["\']?fonts/([^)"\']+)["\']?\)', replace_font, css)
    # Strip unbundled .woff and .ttf fallbacks so offline CSP never triggers 404/font errors
    css_embedded = re.sub(
        r',\s*url\(["\']?fonts/[^)"\']+\.(?:woff|ttf)["\']?\)\s*format\(["\'](?:woff|truetype)["\']\)',
        '',
        css_embedded,
        flags=re.IGNORECASE,
    )
    leftover_fonts = re.findall(r'url\(["\']?fonts/[^)"\']+', css_embedded, flags=re.IGNORECASE)
    if leftover_fonts:
        print(f"❌ Error: Uninlined KaTeX font URLs remain: {leftover_fonts[:5]}")
        sys.exit(1)
    return css_embedded

def sync_sw_cache_name(sw_path, cache_name):
    sw_text = read_text(sw_path)
    updated, count = re.subn(
        r"const CACHE_NAME\s*=\s*['\"][^'\"]+['\"];",
        f"const CACHE_NAME = '{cache_name}';",
        sw_text,
        count=1,
    )
    if count != 1:
        print(f"❌ Error: Could not update CACHE_NAME in {sw_path}")
        sys.exit(1)
    with open(sw_path, "w", encoding="utf-8") as f:
        f.write(updated)

def verify_pwa_assets(base_dir, manifest_path, sw_path):
    manifest = json.loads(read_text(manifest_path))
    rel_paths = []
    start_url = manifest.get("start_url")
    if start_url:
        rel_paths.append(start_url)
    for icon in manifest.get("icons", []):
        if icon.get("src"):
            rel_paths.append(icon["src"])
    for fh in manifest.get("file_handlers", []):
        if fh.get("action"):
            rel_paths.append(fh["action"])
        for icon in fh.get("icons", []):
            if icon.get("src"):
                rel_paths.append(icon["src"])

    sw_text = read_text(sw_path)
    shell_match = re.search(r"const APP_SHELL\s*=\s*\[(.*?)\];", sw_text, re.S)
    if not shell_match:
        print(f"❌ Error: APP_SHELL array not found in {sw_path}")
        sys.exit(1)
    for entry in re.findall(r"['\"]([^'\"]+)['\"]", shell_match.group(1)):
        if entry in ("./", "/"):
            continue
        rel_paths.append(entry)

    missing = []
    for rp in sorted(set(rel_paths)):
        norm = rp[2:] if rp.startswith("./") else rp
        target = os.path.normpath(os.path.join(base_dir, norm))
        if not os.path.exists(target):
            missing.append((rp, target))
    if missing:
        print(f"❌ Error: Missing PWA assets referenced by {manifest_path} / {sw_path}:")
        for rp, target in missing:
            print(f"   - {rp} -> {target}")
        sys.exit(1)

def build_mark_scope(cli_version=None):
    version = read_version(cli_version)
    print("=" * 60)
    print(f"🚀 Starting Mark Scope Single-File Build Pipeline ({version})...")
    print("=" * 60)
    start_time = time.time()

    # 1. Verify existence of required libs
    required_libs = [
        os.path.join(LIBS_DIR, "index.min.js"),
        os.path.join(LIBS_DIR, "index.css"),
        os.path.join(LIBS_DIR, "js", "lute", "lute.min.js"),
        os.path.join(LIBS_DIR, "js", "i18n", "zh_CN.js"),
        os.path.join(LIBS_DIR, "js", "icons", "ant.js"),
        os.path.join(LIBS_DIR, "js", "highlight.js", "highlight.min.js"),
        os.path.join(LIBS_DIR, "js", "highlight.js", "third-languages.js"),
        os.path.join(LIBS_DIR, "js", "highlight.js", "styles", "atom-one-dark.min.css"),
        os.path.join(LIBS_DIR, "js", "highlight.js", "styles", "github.min.css"),
        os.path.join(LIBS_DIR, "js", "katex", "katex.min.js"),
        os.path.join(LIBS_DIR, "js", "katex", "mhchem.min.js"),
        os.path.join(LIBS_DIR, "js", "mermaid", "mermaid.min.js"),
        os.path.join(LIBS_DIR, "css", "content-theme", "dark.css"),
        os.path.join(LIBS_DIR, "css", "content-theme", "light.css"),
    ]
    for lib in required_libs:
        if not os.path.exists(lib):
            print(f"❌ Error: Missing required library file: {lib}")
            sys.exit(1)

    # 2. Read Source Files
    print("[1/5] Reading application source components...")
    html_template = read_text(os.path.join(SRC_DIR, "index.html"))
    shell_css = read_text(os.path.join(SRC_DIR, "styles.css"))
    draft_manager_js = read_text(os.path.join(SRC_DIR, "draft_manager.js"))
    file_io_js = read_text(os.path.join(SRC_DIR, "file_io.js"))
    outline_js = read_text(os.path.join(SRC_DIR, "outline.js"))
    table_manager_js = read_text(os.path.join(SRC_DIR, "table_manager.js"))
    statusbar_js = read_text(os.path.join(SRC_DIR, "statusbar.js"))
    app_js = read_text(os.path.join(SRC_DIR, "app.js"))

    # 3. Read & Prepare Third-party Dependencies
    print("[2/5] Reading and packaging offline third-party dependencies...")
    vditor_css = read_text(os.path.join(LIBS_DIR, "index.css"))
    vditor_js = read_text(os.path.join(LIBS_DIR, "index.min.js"))
    lute_js = read_text(os.path.join(LIBS_DIR, "js", "lute", "lute.min.js"))
    i18n_js = read_text(os.path.join(LIBS_DIR, "js", "i18n", "zh_CN.js"))
    ant_icons_js = read_text(os.path.join(LIBS_DIR, "js", "icons", "ant.js"))
    hljs_js = read_text(os.path.join(LIBS_DIR, "js", "highlight.js", "highlight.min.js"))
    hljs_third_js = read_text(os.path.join(LIBS_DIR, "js", "highlight.js", "third-languages.js"))
    hljs_dark_css = read_text(os.path.join(LIBS_DIR, "js", "highlight.js", "styles", "atom-one-dark.min.css"))
    hljs_light_css = read_text(os.path.join(LIBS_DIR, "js", "highlight.js", "styles", "github.min.css"))
    hljs_css = (
        scope_css_rules(hljs_dark_css, "body.theme-dark")
        + "\n"
        + scope_css_rules(hljs_light_css, "body.theme-light")
    )
    ct_dark_css = read_text(os.path.join(LIBS_DIR, "css", "content-theme", "dark.css"))
    ct_light_css = read_text(os.path.join(LIBS_DIR, "css", "content-theme", "light.css"))
    content_theme_css = (
        scope_css_rules(ct_dark_css, "body.theme-dark")
        + "\n"
        + scope_css_rules(ct_light_css, "body.theme-light")
    )
    katex_js = read_text(os.path.join(LIBS_DIR, "js", "katex", "katex.min.js"))
    katex_chem_js = read_text(os.path.join(LIBS_DIR, "js", "katex", "mhchem.min.js"))
    katex_css = build_katex_css_with_fonts()
    mermaid_js = read_text(os.path.join(LIBS_DIR, "js", "mermaid", "mermaid.min.js"))

    # 4. Assemble Single HTML
    print("[3/5] Inlining assets and applying script safety escapes...")
    out_html = html_template

    # Replace Banner & Version placeholders
    out_html = out_html.replace("<!-- __INLINE_THIRD_PARTY_NOTICE__ -->", build_third_party_banner())
    out_html = out_html.replace("__APP_VERSION__", version)

    # Replace CSS placeholders with safe_style
    out_html = out_html.replace("/* __INLINE_VDITOR_CSS__ */", safe_style(vditor_css))
    out_html = out_html.replace("/* __INLINE_KATEX_CSS__ */", safe_style(katex_css))
    out_html = out_html.replace("/* __INLINE_CONTENT_THEME_CSS__ */", safe_style(content_theme_css))
    out_html = out_html.replace("/* __INLINE_HLJS_CSS__ */", safe_style(hljs_css))
    out_html = out_html.replace("/* __INLINE_SHELL_CSS__ */", safe_style(shell_css))

    # Replace JS placeholders with safe_script
    out_html = out_html.replace("/* __INLINE_LUTE_JS__ */", safe_script(lute_js))
    out_html = out_html.replace("/* __INLINE_I18N_JS__ */", safe_script(i18n_js))
    out_html = out_html.replace("/* __INLINE_ANT_ICONS_JS__ */", safe_script(ant_icons_js))
    out_html = out_html.replace("/* __INLINE_HLJS_JS__ */", safe_script(hljs_js))
    out_html = out_html.replace("/* __INLINE_HLJS_THIRD_JS__ */", safe_script(hljs_third_js))
    out_html = out_html.replace("/* __INLINE_KATEX_JS__ */", safe_script(katex_js))
    out_html = out_html.replace("/* __INLINE_KATEX_CHEM_JS__ */", safe_script(katex_chem_js))
    out_html = out_html.replace("/* __INLINE_MERMAID_JS__ */", safe_script(mermaid_js))
    out_html = out_html.replace("/* __INLINE_VDITOR_JS__ */", safe_script(vditor_js))

    # Replace Application Scripts
    out_html = out_html.replace("/* __INLINE_DRAFT_MANAGER_JS__ */", safe_script(draft_manager_js))
    out_html = out_html.replace("/* __INLINE_FILE_IO_JS__ */", safe_script(file_io_js))
    out_html = out_html.replace("/* __INLINE_OUTLINE_JS__ */", safe_script(outline_js))
    out_html = out_html.replace("/* __INLINE_TABLE_MANAGER_JS__ */", safe_script(table_manager_js))
    out_html = out_html.replace("/* __INLINE_STATUSBAR_JS__ */", safe_script(statusbar_js))
    out_html = out_html.replace("/* __INLINE_APP_JS__ */", safe_script(app_js))

    # Verify no unreplaced placeholders remain
    leftover = re.findall(r'/\*\s*__INLINE_[A-Z0-9_]+__\s*\*/|<!--\s*__INLINE_[A-Z0-9_]+__\s*-->|__APP_VERSION__', out_html)
    if leftover:
        print(f"❌ Error: Unreplaced placeholders remain: {leftover}")
        sys.exit(1)

    # 5. Write to Deliverables
    print("[4/5] Writing production deliverables and SHA-256 checksum...")
    os.makedirs(DELIVERABLES_DIR, exist_ok=True)
    mark_scope_path = os.path.join(DELIVERABLES_DIR, "MarkScope.html")
    index_path = os.path.join(DELIVERABLES_DIR, "index.html")
    sha_path = os.path.join(DELIVERABLES_DIR, "MarkScope.html.sha256")

    with open(mark_scope_path, "w", encoding="utf-8") as f:
        f.write(out_html)

    shutil.copyfile(mark_scope_path, index_path)

    with open(mark_scope_path, "rb") as f:
        digest = hashlib.sha256(f.read()).hexdigest()
    with open(sha_path, "w", encoding="utf-8") as f:
        f.write(f"{digest}  MarkScope.html\n")

    # Sync Service Worker cache names and verify PWA relative paths
    cache_name = f"mark-scope-{version}-{digest[:8]}"
    root_sw = os.path.join(ROOT_DIR, "sw.js")
    root_manifest = os.path.join(ROOT_DIR, "manifest.json")
    deliv_sw = os.path.join(DELIVERABLES_DIR, "sw.js")
    deliv_manifest = os.path.join(DELIVERABLES_DIR, "manifest.json")
    sync_sw_cache_name(root_sw, cache_name)
    sync_sw_cache_name(deliv_sw, cache_name)
    verify_pwa_assets(ROOT_DIR, root_manifest, root_sw)
    verify_pwa_assets(DELIVERABLES_DIR, deliv_manifest, deliv_sw)

    elapsed = time.time() - start_time
    file_size_mb = os.path.getsize(mark_scope_path) / (1024 * 1024)

    print("[5/5] Build Completed Successfully!")
    print(f"  🏷️ Version    : {version}")
    print(f"  📁 Output HTML: {mark_scope_path}")
    print(f"  📁 Mirror HTML: {index_path}")
    print(f"  🔐 SHA-256    : {digest}")
    print(f"  🔁 SW Cache   : {cache_name}")
    print(f"  📦 Total Size : {file_size_mb:.2f} MB ({os.path.getsize(mark_scope_path):,} bytes)")
    print(f"  ⏱️ Time Elapsed: {elapsed:.2f} seconds")
    print("=" * 60)
    return mark_scope_path

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Build standalone MarkScope.html")
    parser.add_argument("--version", default=None, help="Override version from Project/VERSION")
    args = parser.parse_args()
    build_mark_scope(args.version)
