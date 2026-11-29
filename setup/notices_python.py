import email.parser
import glob
import hashlib
import importlib.metadata as md
import json
import os
import re
import subprocess
import sys
import tarfile
import urllib.request
import zipfile
from typing import Dict, List, Optional, Tuple

LOCK = os.path.join("backend", "requirements.lock")
LICENCE_NAME = re.compile(r"^(licen[cs]e|copying|notice|authors|copyright)", re.IGNORECASE)
LICENCE_DIR = re.compile(r"(^|/)licen[cs]es?/", re.IGNORECASE)
CODE_SUFFIXES = (".py", ".pyc", ".pyi", ".so", ".dylib", ".pyd", ".dll", ".h", ".hpp", ".c", ".cpp")
LOCK_LINE = re.compile(r"^([A-Za-z0-9._-]+)==([^\s;\\]+)\s*(?:;\s*([^\\]+?))?\s*\\?$")
HASH_LINE = re.compile(r"--hash=sha256:([0-9a-f]{64})")
WHEEL_PLATFORMS = {
    "win32": ("win_amd64",),
    "linux": ("manylinux_2_28_x86_64", "manylinux_2_17_x86_64", "manylinux2014_x86_64"),
}
NO_FILES = "The distribution carries no licence file; its licence is given above."
NOT_AVAILABLE = "Its licence files were not available where this file was generated."
FROM_SDIST = "The wheel carries no licence file; the text below is from the package's source archive of the same version."
Info = Tuple[str, str, str, List[Tuple[str, str]]]


def norm(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def locked(repo: str) -> Dict[str, dict]:
    found: Dict[str, dict] = {}
    current: Optional[str] = None
    with open(os.path.join(repo, LOCK), encoding="utf-8") as handle:
        for line in handle:
            match = LOCK_LINE.match(line.strip())
            if match:
                current = norm(match.group(1))
                found[current] = {"version": match.group(2), "marker": (match.group(3) or "").strip(), "hashes": set()}
                continue
            if current:
                found[current]["hashes"].update(HASH_LINE.findall(line))
    return found


def _picked(entries: List[Tuple[str, callable]]) -> List[Tuple[str, str]]:
    picked, seen = [], set()
    for text, read in sorted(entries, key=lambda e: e[0]):
        base = text.rsplit("/", 1)[-1]
        if text.endswith(CODE_SUFFIXES) or not (LICENCE_NAME.match(base) or LICENCE_DIR.search(text)):
            continue
        try:
            body = read()
        except OSError:
            continue
        digest = hashlib.sha256(body.encode()).hexdigest()
        if digest not in seen:
            seen.add(digest)
            picked.append((text, body))
    return picked


def _licence(meta) -> str:
    for value in (meta.get("License-Expression"), meta.get("License")):
        if value and len(value) < 120 and "\n" not in value.strip():
            return value.strip()
    classifiers = [c.rsplit("::", 1)[-1].strip() for c in meta.get_all("Classifier") or [] if c.startswith("License ::")]
    return ", ".join(classifiers) or "see the licence text"


def _source(meta) -> str:
    urls = [u.split(",", 1)[-1].strip() for u in meta.get_all("Project-URL") or []]
    return meta.get("Home-page") or (urls[0] if urls else f"https://pypi.org/project/{meta.get('Name')}/")


def from_installed(name: str, version: str) -> Optional[Info]:
    try:
        dist = md.distribution(name)
    except md.PackageNotFoundError:
        return None
    if dist.version != version:
        return None
    entries = [(str(p).replace("\\", "/"), (lambda p=p: dist.locate_file(p).read_text(encoding="utf-8", errors="replace")))
               for p in dist.files or []]
    return dist.version, _licence(dist.metadata), _source(dist.metadata), _picked(entries)


def from_wheel(folder: str, name: str, version: str) -> Optional[Info]:
    for path in sorted(glob.glob(os.path.join(folder, "*.whl"))):
        parts = os.path.basename(path).split("-")
        if len(parts) < 2 or norm(parts[0]) != name or parts[1] != version:
            continue
        with zipfile.ZipFile(path) as wheel:
            listed = wheel.namelist()
            meta_name = next(n for n in listed if n.endswith(".dist-info/METADATA"))
            meta = email.parser.Parser().parsestr(wheel.read(meta_name).decode("utf-8", "replace"))
            entries = [(n, (lambda n=n: wheel.read(n).decode("utf-8", "replace"))) for n in listed if not n.endswith("/")]
            return version, _licence(meta), _source(meta), _picked(entries)
    return None


def _platforms(marker: str) -> Tuple[str, ...]:
    return WHEEL_PLATFORMS["win32"] if "win32" in marker and "!=" not in marker else WHEEL_PLATFORMS["linux"]


def fetch_wheels(repo: str, folder: str) -> List[str]:
    """Downloads, with pip and without dependencies, the wheel of each locked package that is not installed here, and
    keeps it only when its SHA-256 is one the lock records."""
    problems = []
    for name, info in sorted(locked(repo).items()):
        installed = from_installed(name, info["version"])
        if installed is not None:
            failed = None if installed[3] else fetch_sdist(name, info, folder)
            problems += [failed] if failed else []
            continue
        flags = [f"--platform={tag}" for tag in _platforms(info["marker"])]
        command = [sys.executable, "-m", "pip", "download", "--quiet", "--no-deps", "--only-binary=:all:", "--python-version=3.12",
                   "--implementation=cp", *flags, "-d", folder, f"{name}=={info['version']}"]
        if subprocess.run(command, capture_output=True, text=True).returncode != 0:
            problems.append(f"python {name} {info['version']}: no wheel could be downloaded")
            continue
        for path in glob.glob(os.path.join(folder, "*.whl")):
            parts = os.path.basename(path).split("-")
            if norm(parts[0]) == name and parts[1] == info["version"]:
                with open(path, "rb") as handle:
                    digest = hashlib.sha256(handle.read()).hexdigest()
                if digest not in info["hashes"]:
                    os.remove(path)
                    problems.append(f"python {name} {info['version']}: the downloaded wheel is not one the lock records")
    return problems


def from_sdist(folder: str, name: str, version: str) -> List[Tuple[str, str]]:
    for path in sorted(glob.glob(os.path.join(folder, "*.tar.gz"))):
        stem = os.path.basename(path)[: -len(".tar.gz")]
        if norm(stem.rsplit("-", 1)[0]) != name or stem.rsplit("-", 1)[-1] != version:
            continue
        with tarfile.open(path, "r:gz") as archive:
            members = [m for m in archive.getmembers() if m.isfile() and m.name.count("/") == 1]
            entries = [(m.name.split("/", 1)[1], (lambda m=m: archive.extractfile(m).read().decode("utf-8", "replace"))) for m in members]
            return _picked(entries)
    return []


def fetch_sdist(name: str, info: dict, folder: str) -> Optional[str]:
    """Downloads the source archive of a locked package whose wheel carries no licence file, read only for its licence
    files and never built, and keeps it only when its SHA-256 is one the lock records."""
    try:
        with urllib.request.urlopen(f"https://pypi.org/pypi/{name}/{info['version']}/json", timeout=60) as answer:
            urls = json.load(answer)["urls"]
        sdist = next(u for u in urls if u["packagetype"] == "sdist" and u["digests"]["sha256"] in info["hashes"])
        with urllib.request.urlopen(sdist["url"], timeout=120) as answer:
            body = answer.read()
    except (OSError, ValueError, KeyError, StopIteration):
        return f"python {name} {info['version']}: no source archive the lock records could be downloaded"
    if hashlib.sha256(body).hexdigest() not in info["hashes"]:
        return f"python {name} {info['version']}: the downloaded source archive is not one the lock records"
    with open(os.path.join(folder, os.path.basename(sdist["filename"])), "wb") as handle:
        handle.write(body)
    return None


def describe(name: str, version: str, wheels: Optional[str], previous: Dict[Tuple[str, str], Info]) -> Tuple[Info, str]:
    found = from_installed(name, version) or (from_wheel(wheels, name, version) if wheels else None)
    if found and not found[3] and wheels:
        files = from_sdist(wheels, name, version)
        if files:
            return (*found[:3], files), FROM_SDIST
    if found and not found[3] and previous.get((name, version), (0, 0, 0, []))[3]:
        return (*found[:3], previous[(name, version)][3]), FROM_SDIST
    if found:
        return found, "" if found[3] else NO_FILES
    kept = previous.get((name, version))
    if kept and kept[3]:
        print(f"kept from the previous file (not installed here): {name} {version}", file=sys.stderr)
        return kept, ""
    return (version, "unknown here", f"https://pypi.org/project/{name}/{version}/", []), NOT_AVAILABLE
