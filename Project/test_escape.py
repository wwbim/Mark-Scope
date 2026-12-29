# -*- coding: utf-8 -*-
"""Check </script and <!-- occurrences inside bundled vendor JS files (CWD-independent)."""
import pathlib
import re

PROJECT_DIR = pathlib.Path(__file__).resolve().parent
vditor_dir = PROJECT_DIR / "libs" / "vditor"


def safe_script(content):
    escaped = re.sub(r"</script", r"<\/script", content, flags=re.IGNORECASE)
    return escaped.replace("<!--", r"\x3c!--")


files = [
    vditor_dir / "index.min.js",
    vditor_dir / "js" / "lute" / "lute.min.js",
    vditor_dir / "js" / "i18n" / "zh_CN.js",
    vditor_dir / "js" / "icons" / "ant.js",
    vditor_dir / "js" / "highlight.js" / "highlight.min.js",
    vditor_dir / "js" / "highlight.js" / "third-languages.js",
    vditor_dir / "js" / "katex" / "katex.min.js",
    vditor_dir / "js" / "katex" / "mhchem.min.js",
    vditor_dir / "js" / "mermaid" / "mermaid.min.js",
]

for f in files:
    raw = f.read_text(encoding="utf-8", errors="strict")
    escaped = safe_script(raw)
    sc_before = len(re.findall(r"</script", raw, re.I))
    sc_after = len(re.findall(r"</script", escaped, re.I))
    cm_before = raw.count("<!--")
    cm_after = escaped.count("<!--")
    print(f"{f.name}: </script {sc_before}->{sc_after}, <!-- {cm_before}->{cm_after}")
