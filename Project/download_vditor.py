# -*- coding: utf-8 -*-
"""
Download and extract Vditor distribution files into Project/libs/vditor.
Supports:
- HTTP timeout & optional SHA-256 integrity verification
- Tar-Slip path traversal & symlink protection
- Preserving upstream LICENSE and package.json alongside dist/
"""
import argparse
import hashlib
import io
import os
import shutil
import sys
import tarfile
import urllib.request

DEFAULT_VERSION = "3.11.3"
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
LIBS_DIR = os.path.join(BASE_DIR, "libs", "vditor")


def safe_extract_member(tf, member, target_root, dest_rel_path):
    """Extract a regular file member strictly inside target_root."""
    if not member.isfile():
        return False
    real_root = os.path.realpath(target_root)
    candidate = os.path.realpath(os.path.join(real_root, dest_rel_path))
    if os.path.commonpath([real_root, candidate]) != real_root:
        raise ValueError(f"Blocked tar path traversal entry: {member.name}")
    os.makedirs(os.path.dirname(candidate), exist_ok=True)
    src_f = tf.extractfile(member)
    if src_f is None:
        return False
    with src_f, open(candidate, "wb") as dst_f:
        shutil.copyfileobj(src_f, dst_f)
    return True


def main():
    parser = argparse.ArgumentParser(description="Download and safely extract Vditor offline assets.")
    parser.add_argument("--version", default=DEFAULT_VERSION, help=f"Vditor npm version (default: {DEFAULT_VERSION})")
    parser.add_argument(
        "--sha256",
        default=os.environ.get("VDITOR_TGZ_SHA256", ""),
        help="Expected SHA-256 digest of the downloaded tarball (or set VDITOR_TGZ_SHA256)",
    )
    parser.add_argument(
        "--allow-unverified",
        action="store_true",
        help="Proceed with extraction even when no --sha256 digest is supplied",
    )
    parser.add_argument("--timeout", type=int, default=30, help="HTTP request timeout in seconds")
    args = parser.parse_args()

    url = f"https://registry.npmjs.org/vditor/-/vditor-{args.version}.tgz"
    print(f"Downloading Vditor v{args.version} from {url}...")
    req = urllib.request.Request(url, headers={"User-Agent": "MarkScope-Builder/1.0"})
    with urllib.request.urlopen(req, timeout=args.timeout) as resp:
        tar_bytes = resp.read()

    actual_sha256 = hashlib.sha256(tar_bytes).hexdigest()
    print(f"Downloaded {len(tar_bytes):,} bytes (SHA-256: {actual_sha256}).")

    if args.sha256:
        if actual_sha256.lower() != args.sha256.strip().lower():
            print(
                f"ERROR: SHA-256 mismatch! Expected {args.sha256.strip()}, got {actual_sha256}. Aborting extraction.",
                file=sys.stderr,
            )
            sys.exit(1)
        print("SHA-256 integrity verified.")
    elif not args.allow_unverified:
        print(
            "ERROR: No --sha256 digest provided. Pass --sha256 <digest> (or VDITOR_TGZ_SHA256) "
            "or explicitly pass --allow-unverified.",
            file=sys.stderr,
        )
        sys.exit(1)
    else:
        print("WARNING: Extracting without SHA-256 verification (--allow-unverified).")

    os.makedirs(LIBS_DIR, exist_ok=True)
    dist_prefix = "package/dist/"
    extra_files = {
        "package/LICENSE": "LICENSE",
        "package/package.json": "package.json",
    }

    count = 0
    with tarfile.open(fileobj=io.BytesIO(tar_bytes), mode="r:gz") as tf:
        for member in tf.getmembers():
            if not member.isfile():
                continue
            if member.name.startswith(dist_prefix):
                rel_path = member.name[len(dist_prefix):]
                if rel_path and safe_extract_member(tf, member, LIBS_DIR, rel_path):
                    count += 1
            elif member.name in extra_files:
                if safe_extract_member(tf, member, LIBS_DIR, extra_files[member.name]):
                    count += 1

    print(f"Extracted {count} regular files safely into {LIBS_DIR}.")


if __name__ == "__main__":
    main()
