# -*- coding: utf-8 -*-
"""
Parameterized GitHub Release Publisher for Mark Scope.
- Prefers GITHUB_TOKEN / GH_TOKEN environment variables
- Only falls back to `git credential fill` when --use-git-credential is passed explicitly
- Supports --dry-run (zero network calls) and uploads MarkScope.html + .sha256 checksum
"""
import argparse
import json
import os
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.dirname(BASE_DIR)
DELIVERABLES_DIR = os.path.join(ROOT_DIR, "Deliverables")
VERSION_FILE = os.path.join(BASE_DIR, "VERSION")
DEFAULT_REPO = "wwbim/Mark-Scope"


def read_default_tag():
    if os.path.exists(VERSION_FILE):
        with open(VERSION_FILE, "r", encoding="utf-8") as f:
            ver = f.read().strip()
            if ver:
                return ver
    return "v1.0.0"


def get_token(use_git_credential=False):
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if token:
        return token.strip()
    if not use_git_credential:
        return None
    input_data = b"protocol=https\nhost=github.com\n"
    proc = subprocess.Popen(
        ["git", "credential", "fill"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    out, _ = proc.communicate(input_data, timeout=15)
    if proc.returncode != 0:
        return None
    for line in out.decode("utf-8", errors="ignore").splitlines():
        if line.startswith("password="):
            return line[len("password="):].strip()
    return None


def safe_error_summary(http_err):
    try:
        raw = http_err.read().decode("utf-8", errors="ignore")
        parsed = json.loads(raw)
        return parsed.get("message") or f"HTTP {http_err.code}"
    except Exception:
        return f"HTTP {http_err.code}"


def build_default_body(tag):
    return (
        f"## Mark Scope {tag}\n\n"
        f"- **Standalone Offline Single-File**: Download `MarkScope.html` and open directly in any modern browser.\n"
        f"- **Integrity**: Verify with `MarkScope.html.sha256` if attached.\n"
        f"- **Third-Party Notices**: See `THIRD_PARTY_NOTICES.md`.\n"
    )


def main():
    parser = argparse.ArgumentParser(description="Publish a Mark Scope GitHub Release.")
    parser.add_argument("--repo", default=DEFAULT_REPO, help=f"GitHub owner/repo (default: {DEFAULT_REPO})")
    parser.add_argument("--tag", default=read_default_tag(), help="Release tag (default: Project/VERSION)")
    parser.add_argument("--title", default=None, help="Release title")
    parser.add_argument("--notes-file", default=None, help="Path to Markdown release notes file")
    parser.add_argument("--timeout", type=int, default=60, help="HTTP timeout in seconds")
    parser.add_argument("--dry-run", action="store_true", help="Print plan without making network requests")
    parser.add_argument(
        "--use-git-credential",
        action="store_true",
        help="Explicitly allow reading GitHub token from `git credential fill` if env vars are unset",
    )
    args = parser.parse_args()

    title = args.title or f"Mark Scope {args.tag} - 100% 离线单文件 Markdown 编辑与阅读器"
    if args.notes_file:
        with open(args.notes_file, "r", encoding="utf-8") as f:
            body = f.read()
    else:
        body = build_default_body(args.tag)

    assets = []
    main_html = os.path.join(DELIVERABLES_DIR, "MarkScope.html")
    sha_file = os.path.join(DELIVERABLES_DIR, "MarkScope.html.sha256")
    if os.path.exists(main_html):
        assets.append((main_html, "MarkScope.html", "text/html", "Standalone Offline Viewer & Editor"))
    else:
        print(f"ERROR: Missing artifact {main_html}", file=sys.stderr)
        sys.exit(1)
    if os.path.exists(sha_file):
        assets.append((sha_file, "MarkScope.html.sha256", "text/plain", "SHA-256 Checksum"))

    if args.dry_run:
        print("[DRY RUN] Release plan (zero network calls made):")
        print(f"  Repo  : {args.repo}")
        print(f"  Tag   : {args.tag}")
        print(f"  Title : {title}")
        for path, name, ctype, _ in assets:
            print(f"  Asset : {name} ({os.path.getsize(path):,} bytes, {ctype})")
        return

    token = get_token(use_git_credential=args.use_git_credential)
    if not token:
        print(
            "ERROR: No GitHub token available. Set GITHUB_TOKEN (or GH_TOKEN), "
            "or explicitly pass --use-git-credential.",
            file=sys.stderr,
        )
        sys.exit(1)

    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github.v3+json",
        "User-Agent": "MarkScope-Release-Script",
    }

    release_payload = json.dumps({
        "tag_name": args.tag,
        "target_commitish": "main",
        "name": title,
        "body": body,
        "draft": False,
        "prerelease": False,
    }).encode("utf-8")

    req = urllib.request.Request(
        f"https://api.github.com/repos/{args.repo}/releases",
        data=release_payload,
        headers=headers,
        method="POST",
    )

    try:
        with urllib.request.urlopen(req, timeout=args.timeout) as resp:
            release_data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        print(f"Release creation returned {e.code}: {safe_error_summary(e)}")
        req_get = urllib.request.Request(
            f"https://api.github.com/repos/{args.repo}/releases/tags/{urllib.parse.quote(args.tag)}",
            headers=headers,
        )
        with urllib.request.urlopen(req_get, timeout=args.timeout) as resp:
            release_data = json.loads(resp.read().decode("utf-8"))

    existing_assets = {a.get("name") for a in release_data.get("assets", [])}
    upload_base = release_data["upload_url"].split("{")[0]
    html_url = release_data.get("html_url", "")
    print(f"Release ready: ID={release_data['id']}, URL={html_url}")

    for path, asset_name, content_type, label in assets:
        if asset_name in existing_assets:
            print(f"SKIP: Asset '{asset_name}' already exists on release {args.tag}.")
            continue
        with open(path, "rb") as f:
            file_bytes = f.read()
        upload_url = f"{upload_base}?name={urllib.parse.quote(asset_name)}&label={urllib.parse.quote(label)}"
        upload_headers = {
            **headers,
            "Content-Type": content_type,
            "Content-Length": str(len(file_bytes)),
        }
        upload_req = urllib.request.Request(upload_url, data=file_bytes, headers=upload_headers, method="POST")
        try:
            with urllib.request.urlopen(upload_req, timeout=args.timeout) as resp:
                asset_data = json.loads(resp.read().decode("utf-8"))
                print(f"Uploaded: {asset_name} ({asset_data.get('size'):,} bytes)")
        except urllib.error.HTTPError as e:
            print(f"ERROR: Upload failed for {asset_name}: {safe_error_summary(e)}", file=sys.stderr)
            sys.exit(1)

    print(f"Done. Release URL: {html_url}")


if __name__ == "__main__":
    main()
