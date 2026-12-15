"""Fetches FormCAD's modeling kernel and mesher for Android from the formai-binaries release named in their
records (backend/app/data/kernel-licence.json, mesher-licence.json), with the triple aarch64-linux-android,
checks every file against the record, and puts each worker into jniLibs as lib<name>.so so Android installs
it as an executable the app may run.

  python3 setup/android_binaries.py --out android/staged/jniLibs/arm64-v8a --licences android/staged/python/licences

A set with no Android build in its record stops the build, unless FORMAI_ANDROID_ALLOW_MISSING_BINARIES=1.
"""
import argparse
import hashlib
import json
import os
import shutil
import sys
import tarfile
import tempfile
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
DATA = REPO / "backend" / "app" / "data"
TRIPLE = "aarch64-linux-android"
SETS = (("kernel-licence.json", "formcad-kernel"), ("mesher-licence.json", "formcad-mesher"))
LIMIT = 800 << 20


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def fetch(url: str, target: Path) -> None:
    with urllib.request.urlopen(url, timeout=600) as response, target.open("wb") as out:
        got = 0
        while chunk := response.read(1 << 20):
            got += len(chunk)
            if got > LIMIT:
                raise SystemExit(f"{url} is larger than {LIMIT >> 20} MB")
            out.write(chunk)


def place(record: str, program: str, out: Path, licences: Path, work: Path) -> bool:
    rec = json.loads((DATA / record).read_text(encoding="utf-8"))
    release = str(rec.get("release") or "")
    files = {str(e["path"]): str(e["sha256"]).lower() for e in rec.get("files", []) if e.get("triple") == TRIPLE}
    if not release or program not in files:
        return False
    archive = work / f"{program}.tar.gz"
    fetch(str(rec["url"]).format(release=release, triple=TRIPLE), archive)
    with tarfile.open(archive) as bundle:
        bundle.extractall(work / program, filter="data")
    folder = work / program / str(rec["folder"]).format(release=release, triple=TRIPLE)
    for rel, want in files.items():
        if not (folder / rel).is_file() or sha256(folder / rel) != want:
            raise SystemExit(f"{program} {release}: {rel} does not match the record; nothing was placed")
    out.mkdir(parents=True, exist_ok=True)
    target = out / f"lib{program.replace('-', '_')}.so"
    shutil.copy2(folder / program, target)
    target.chmod(0o755)
    licences.mkdir(parents=True, exist_ok=True)
    for rel in files:
        if rel != program and not rel.endswith((".so", ".dylib", ".dll")):
            shutil.copy2(folder / rel, licences / f"{program}-{Path(rel).name}")
    print(f"{program} {release}: placed {target.name}")
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--licences", required=True, type=Path)
    args = parser.parse_args()
    allow = os.environ.get("FORMAI_ANDROID_ALLOW_MISSING_BINARIES") == "1"
    with tempfile.TemporaryDirectory(prefix="formcad-android-binaries-") as temp:
        for record, program in SETS:
            if place(record, program, args.out.resolve(), args.licences.resolve(), Path(temp)):
                continue
            name = record.removesuffix("-licence.json")
            if not allow:
                print(f"STOP: formai-binaries has no {TRIPLE} release of {name} yet; publish it first", file=sys.stderr)
                return 1
            print(f"{program}: no {TRIPLE} build in its record; this APK goes without it")
    return 0


if __name__ == "__main__":
    sys.exit(main())
