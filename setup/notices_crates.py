import glob
import json
import os
import re
import subprocess
import tomllib
from typing import Dict, List, Optional, Tuple

ROOT_CRATE = "formcad"
LICENCE_PREFIXES = ("LICENSE", "LICENCE", "COPYING", "NOTICE", "COPYRIGHT", "UNLICENSE", "AUTHORS")
Crate = Tuple[str, str]
VENDORED = os.path.join(os.path.dirname(os.path.abspath(__file__)), "licence_texts", "crate")
SOURCE_FILE = "SOURCE.txt"


def locked_crates(tauri_dir: str) -> List[Crate]:
    with open(os.path.join(tauri_dir, "Cargo.lock"), "rb") as handle:
        packages = tomllib.load(handle)["package"]
    versions: Dict[str, List[str]] = {}
    for package in packages:
        versions.setdefault(package["name"], []).append(package["version"])
    by_key = {(p["name"], p["version"]): p for p in packages}
    root = next(p for p in packages if p["name"] == ROOT_CRATE)
    seen, queue = set(), [(root["name"], root["version"])]
    while queue:
        key = queue.pop()
        for spec in by_key[key].get("dependencies", []):
            dep = _dependency(spec, versions)
            if dep not in seen:
                seen.add(dep)
                queue.append(dep)
    return sorted(crate for crate in seen if "source" in by_key[crate])


def _dependency(spec: str, versions: Dict[str, List[str]]) -> Crate:
    parts = spec.split(" ")
    if len(parts) >= 2:
        return parts[0], parts[1]
    return parts[0], versions[parts[0]][0]


def cargo_home() -> str:
    return os.environ.get("CARGO_HOME") or os.path.join(os.path.expanduser("~"), ".cargo")


def cargo_metadata(tauri_dir: str, offline: bool) -> Dict[Crate, dict]:
    cargo = os.environ.get("CARGO", "cargo")
    command = [cargo, "metadata", "--format-version", "1", "--locked"] + (["--offline"] if offline else [])
    try:
        done = subprocess.run(command, cwd=tauri_dir, capture_output=True, text=True, check=True, timeout=900)
    except (OSError, subprocess.SubprocessError):
        return {}
    return {(p["name"], p["version"]): p for p in json.loads(done.stdout)["packages"]}


def registry_manifest(crate: Crate) -> Optional[str]:
    found = glob.glob(os.path.join(cargo_home(), "registry", "src", "*", f"{crate[0]}-{crate[1]}", "Cargo.toml"))
    return sorted(found)[0] if found else None


def _from_manifest(path: str) -> dict:
    with open(path, "rb") as handle:
        package = tomllib.load(handle).get("package", {})
    return {"license": package.get("license"), "license_file": package.get("license-file"),
            "repository": package.get("repository"), "manifest_path": path}


def describe(crate: Crate, metadata: Dict[Crate, dict]) -> dict:
    manifest = registry_manifest(crate)
    meta = _from_manifest(manifest) if manifest else metadata.get(crate, {})
    folder = os.path.dirname(meta["manifest_path"]) if meta.get("manifest_path") else None
    files = _licence_files(folder, meta.get("license_file")) if folder and os.path.isdir(folder) else []
    state = "files" if files else ("no-files" if folder and os.path.isdir(folder) else "missing")
    vendored = vendored_texts(crate) if not files else None
    note = ""
    if vendored:
        files, note = vendored
        state = "vendored"
    return {
        "licence": meta.get("license") or ("see licence file" if meta.get("license_file") else "unknown here"),
        "source": meta.get("repository") or f"https://crates.io/crates/{crate[0]}/{crate[1]}",
        "files": files,
        "state": state,
        "note": note,
    }


def vendored_texts(crate: Crate, root: str = VENDORED) -> Optional[Tuple[List[Tuple[str, str]], str]]:
    """Licence texts kept in setup/licence_texts for a crate whose published package ships none."""
    folder = os.path.join(root, f"{crate[0]}-{crate[1]}")
    source = os.path.join(folder, SOURCE_FILE)
    if not os.path.isfile(source):
        return None
    names = sorted(name for name in os.listdir(folder) if name != SOURCE_FILE and os.path.isfile(os.path.join(folder, name)))
    if not names:
        return None
    files = [(name, _read(os.path.join(folder, name))) for name in names]
    text = _read(source)
    return files + [(SOURCE_FILE, text)], vendored_note(text)


def vendored_note(source_text: str) -> str:
    """One line naming where the vendored texts came from, taken from their SOURCE.txt."""
    if source_text.startswith("reconstructed"):
        standard = re.search(r"^Standard text: (.+)$", source_text, re.MULTILINE)
        spdx = re.search(r"^Declared licence: (.+)$", source_text, re.MULTILINE)
        licence = f"SPDX {spdx.group(1)} text" if spdx else "SPDX text"
        origin = standard.group(1) if standard else "the SPDX licence list"
        return ("The published crate carries no licence file and none exists upstream; the text below is reconstructed "
                f"from the {licence} ({origin}), as SOURCE.txt below records.")
    repo = re.search(r"^Repository: (.+)$", source_text, re.MULTILINE)
    refs = re.findall(r"^Ref: (\S+)$", source_text, re.MULTILINE)
    where = f"{repo.group(1) if repo else 'its repository'} at {refs[0] if refs else 'the published commit'}"
    later = f", with texts added upstream later at {refs[1]}" if len(refs) > 1 else ""
    return (f"The published crate carries no licence file; the text below is the upstream licence file from {where}"
            f"{later}, as SOURCE.txt below records.")


def _read(path: str) -> str:
    with open(path, "r", encoding="utf-8", errors="replace") as handle:
        return handle.read()


def _licence_files(folder: str, named: Optional[str]) -> List[Tuple[str, str]]:
    names = sorted(name for name in os.listdir(folder) if name.upper().startswith(LICENCE_PREFIXES)
                   and os.path.isfile(os.path.join(folder, name)))
    if named and named not in names and os.path.isfile(os.path.join(folder, named)):
        names.append(named)
    files = []
    for name in names:
        with open(os.path.join(folder, name), "r", encoding="utf-8", errors="replace") as handle:
            files.append((name, handle.read()))
    return files


def missing_sources(crates: List[Crate]) -> bool:
    return any(registry_manifest(crate) is None for crate in crates)
