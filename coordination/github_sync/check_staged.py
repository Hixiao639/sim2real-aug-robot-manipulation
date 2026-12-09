#!/usr/bin/env python3
"""Reject secrets and bulky/raw archives before a public GitHub commit."""
from pathlib import PurePosixPath
import re
import subprocess
import sys

MAX_FILE = 25 * 1024 * 1024
MAX_COMMIT = 50 * 1024 * 1024
FORBIDDEN_PARTS = {"partial_original", "native_runs", "source_metadata",
                   "experiments", "logs", "__pycache__", ".venv", ".aws"}
FORBIDDEN_NAMES = {"qzong_ed25519", "id_rsa", "id_ed25519",
                   "credentials", "credentials.json", ".env", ".env.local"}
MARKERS = (b"-----BEGIN " + b"OPENSSH PRIVATE KEY-----",
           b"-----BEGIN " + b"RSA PRIVATE KEY-----",
           b"-----BEGIN " + b"EC PRIVATE KEY-----",
           b"gh" + b"p_", b"github" + b"_pat_", b"AK" + b"IA", b"xox" + b"b-")
TEXT_EXT = {".py", ".sh", ".md", ".json", ".jsonl", ".txt", ".yaml",
            ".yml", ".toml", ".ini", ".cfg", ".usda", ".csv", ".xml",
            ".urdf", ".patch"}
BLOCKED_DATA_EXT = {".png", ".jpg", ".jpeg", ".npz", ".npy", ".usd",
                    ".usdc", ".usdz", ".mp4", ".mov", ".tfrecord",
                    ".parquet", ".zip", ".tar", ".gz", ".pdf", ".docx",
                    ".pptx", ".xlsx", ".bin"}


def git(*args: str) -> bytes:
    return subprocess.check_output(["git", *args])


def main() -> int:
    names = list(filter(None, git("diff", "--cached", "--name-only", "-z",
                                  "--diff-filter=ACMRT").split(b"\0")))
    errors = []
    total = 0
    for raw in names:
        try:
            name = raw.decode("utf-8")
        except UnicodeDecodeError:
            errors.append("non-UTF-8 staged path")
            continue
        path = PurePosixPath(name)
        if path.name in FORBIDDEN_NAMES or path.suffix.lower() in {".pem", ".key", ".p12", ".pfx"}:
            errors.append("credential-like filename: " + name)
            continue
        if any(part in FORBIDDEN_PARTS for part in path.parts):
            errors.append("raw/private archive path: " + name)
            continue
        if path.suffix.lower() in BLOCKED_DATA_EXT:
            errors.append("binary/data asset needs separate rights review: " + name)
            continue
        try:
            data = git("show", ":" + name)
        except subprocess.CalledProcessError:
            errors.append("cannot inspect staged bytes: " + name)
            continue
        total += len(data)
        if len(data) > MAX_FILE:
            errors.append("file exceeds 25 MiB: " + name)
        if b"\0" in data:
            errors.append("binary bytes in staged file: " + name)
        if path.suffix.lower() in TEXT_EXT:
            if any(marker in data for marker in MARKERS):
                errors.append("possible credential content: " + name)
            if re.search(rb"(?im)^\s*(?:password|secret_key|api_key)\s*[:=]\s*['\"]?[^\s'\"#]{8,}", data):
                errors.append("possible credential assignment: " + name)
    if total > MAX_COMMIT:
        errors.append("staged content exceeds 50 MiB; split or keep raw data outside Git")
    if errors:
        for error in errors:
            print("PUBLIC_SYNC_REJECT: " + error, file=sys.stderr)
        return 2
    print(f"PUBLIC_SYNC_CHECK_OK files={len(names)} bytes={total}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
