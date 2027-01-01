"""Package app/ for a release.

    python scripts/make_release.py

Writes, in dist/:
    RK4-app-<version>.zip   everything in app/, ready to unpack
    manifest.json           what the launcher reads to decide on an update

The zip is reproducible: the same app/ always gives the same bytes, so the
same SHA-256.
"""

import hashlib
import json
import re
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "app"
DIST = ROOT / "dist"

SKIP_DIRS = {"__pycache__", ".pytest_cache"}
SKIP_FILES = {".DS_Store", "Thumbs.db"}
SKIP_SUFFIXES = {".pyc", ".pyo"}

FIXED_TIME = (1980, 1, 1, 0, 0, 0)   # earliest date a zip can hold
VERSION_RE = re.compile(r"\d+\.\d+\.\d+")


def read_app_json():
    info = json.loads((APP / "app.json").read_text(encoding="utf-8"))
    for key in ("version", "min_launcher"):
        if not VERSION_RE.fullmatch(str(info.get(key, ""))):
            sys.exit(f"app.json: '{key}' must look like 1.2.3, got {info.get(key)!r}")
    return info


def files_to_pack():
    """Every file in app/, in a fixed order, without caches."""
    for path in sorted(APP.rglob("*")):
        rel = path.relative_to(APP)
        if path.is_dir():
            continue
        if any(part in SKIP_DIRS for part in rel.parts):
            continue
        if path.name in SKIP_FILES or path.suffix in SKIP_SUFFIXES:
            continue
        yield path, rel.as_posix()


def write_zip(zip_path):
    count = 0
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for path, name in files_to_pack():
            entry = zipfile.ZipInfo(name, date_time=FIXED_TIME)
            entry.compress_type = zipfile.ZIP_DEFLATED
            entry.external_attr = 0o644 << 16      # same permissions on every OS
            zf.writestr(entry, path.read_bytes())
            count += 1
    return count


def sha256_of(path):
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main():
    info = read_app_json()
    version = info["version"]
    DIST.mkdir(exist_ok=True)

    zip_name = f"RK4-app-{version}.zip"
    zip_path = DIST / zip_name
    count = write_zip(zip_path)

    manifest = {
        "version": version,
        "min_launcher": info["min_launcher"],
        "file": zip_name,
        "sha256": sha256_of(zip_path),
        "size": zip_path.stat().st_size,
    }
    (DIST / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n",
                                        encoding="utf-8")

    print(f"{zip_path.relative_to(ROOT)}: {count} files, {manifest['size']:,} bytes")
    print(f"sha256 {manifest['sha256']}")


if __name__ == "__main__":
    main()