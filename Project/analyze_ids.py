# -*- coding: utf-8 -*-
"""Inspect Vditor Script/Style IDs and /dist/ paths (CWD-independent)."""
import pathlib
import re

PROJECT_DIR = pathlib.Path(__file__).resolve().parent
target = PROJECT_DIR / "libs" / "vditor" / "index.js"
if not target.exists():
    target = PROJECT_DIR / "libs" / "vditor" / "index.min.js"

content = target.read_text(encoding="utf-8", errors="ignore")
matches = re.findall(r'[\'"]([a-zA-Z0-9_-]*(?:Script|Style)[a-zA-Z0-9_-]*)[\'"]', content)
print(f"Scanning: {target}")
print("Matches with Script/Style in name:")
for m in sorted(set(matches)):
    print(" -", m)

paths = re.findall(r'[\'"](/dist/[^\'"]+)[\'"]', content)
print("\nPaths with /dist/:")
for p in sorted(set(paths)):
    print(" -", p)
