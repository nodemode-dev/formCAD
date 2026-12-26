#!/usr/bin/env python3
import argparse
import base64
import hashlib
import json
import os
import re
import sys
import time
import uuid
from pathlib import Path

SPEC = "1.6"
HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "formCAD-binaries" / "tools")]
sys.dont_write_bytecode = True

import component_list  # noqa: E402
import fcbin  # noqa: E402
import pin_packages  # noqa: E402

WORKER_CODE = "Apache-2.0"


def python_components(part, lock, table):
    """The packages of a lock with licence, needs and file hashes from python-packages.json, which pin_packages.py writes."""
    known = table.get(part, {})
    pins = pin_packages.pins(lock)
    out, problems = [], []
    for key, version in sorted(pins.items()):
        row = known.get(key)
        if not row or row["version"] != version:
            problems.append(f"{key} {version} is not in release/sbom/python-packages.json ({row['version'] if row else 'no row'}); run release/sbom/pin_packages.py")
            row = {"name": key, "licence": None, "needs": [], "files": {}}
        out.append(
            {
                "name": row["name"],
                "version": version,
                "purl": f"pkg:pypi/{key}@{version}",
                "licence": row["licence"],
                "hashes": [("SHA-256", h) for h in dict.fromkeys(row["files"].values())],
                "files": row["files"],
                "requires": [d for d in row["needs"] if d in pins],
                "key": key,
            }
        )
    return out, problems


def noticed(repo, kind):
    """Licences of one kind of component as THIRD-PARTY-NOTICES.txt states them; setup/notices.py --check keeps that file whole."""
    path = Path(repo) / "THIRD-PARTY-NOTICES.txt"
    text = path.read_text(encoding="utf-8") if path.is_file() else ""
    rows = re.findall(rf"^{kind}: (\S+) (\S+)\nLicence: (.+)\nSource: (.+)$", text, re.MULTILINE)
    return {(name, version): (licence, source) for name, version, licence, source in rows}


def runtime_components(repo):
    out = []
    for (name, version), (licence, source) in sorted(noticed(repo, "runtime").items()):
        out.append({"name": name, "version": version, "ref": f"runtime/{name}", "licence": licence, "url": source, "hashes": [], "requires": [], "key": f"runtime/{name}"})
    return out


def npm_components(path, include_dev):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    out = []
    for key, pkg in sorted(data.get("packages", {}).items()):
        if not key or "node_modules/" not in key:
            continue
        if pkg.get("dev") and not include_dev:
            continue
        name = key.rsplit("node_modules/", 1)[1]
        hashes = []
        integrity = pkg.get("integrity", "")
        if integrity.startswith("sha512-"):
            hashes.append(("SHA-512", base64.b64decode(integrity[7:]).hex()))
        elif integrity.startswith("sha256-"):
            hashes.append(("SHA-256", base64.b64decode(integrity[7:]).hex()))
        purl_name = name.replace("@", "%40", 1) if name.startswith("@") else name
        lic = pkg.get("license")
        if isinstance(lic, dict):
            lic = lic.get("type")
        out.append(
            {
                "name": name,
                "version": pkg["version"],
                "purl": f"pkg:npm/{purl_name}@{pkg['version']}",
                "licence": lic if isinstance(lic, str) else None,
                "hashes": hashes,
                "requires": [],
                "key": key,
            }
        )
    return out


def cargo_components(path, licences):
    out = []
    block = {}
    blocks = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if line.startswith("[[package]]"):
            block = {}
            blocks.append(block)
        else:
            match = re.match(r'^(\w+) = "(.*)"$', line)
            if match and blocks:
                block[match.group(1)] = match.group(2)
    for item in blocks:
        if not item.get("source"):
            continue
        licence, _source = licences.get((item["name"], item["version"]), (None, None))
        out.append(
            {
                "name": item["name"],
                "version": item["version"],
                "purl": f"pkg:cargo/{item['name']}@{item['version']}",
                "licence": re.sub(r"\s*/\s*", " OR ", licence) if licence else None,
                "hashes": [("SHA-256", item["checksum"])] if item.get("checksum") else [],
                "requires": [],
                "key": f"{item['name']}@{item['version']}",
            }
        )
    return sorted(out, key=lambda c: (c["name"], c["version"]))


def build(component, version, licence, comps, source_name, source_files, title):
    digest = hashlib.sha256()
    for part in source_files:
        digest.update(Path(part).read_bytes())
    serial = uuid.uuid5(uuid.NAMESPACE_URL, f"formcad/{component}/{version}/{digest.hexdigest()}")
    stamp = os.environ.get("SOURCE_DATE_EPOCH")
    when = time.gmtime(int(stamp)) if stamp else time.gmtime()
    root_ref = f"formcad-{component}@{version}"
    components, refs = [], {}
    for comp in comps:
        ref = comp.get("purl") or comp["ref"]
        refs[comp["key"]] = ref
        entry = {"type": "library", "bom-ref": ref, "name": comp["name"], "version": comp["version"], "scope": "required"}
        if comp.get("purl"):
            entry["purl"] = comp["purl"]
        lic = component_list.licence_entry(comp["licence"])
        if lic:
            entry["licenses"] = lic
        if comp["hashes"]:
            entry["hashes"] = [{"alg": a, "content": h} for a, h in comp["hashes"]]
        if comp.get("files"):
            page = f"https://pypi.org/project/{comp['key']}/{comp['version']}/#files"
            entry["externalReferences"] = [
                {"type": "distribution", "url": page, "comment": name, "hashes": component_list.hashed(digest)} for name, digest in comp["files"].items()
            ]
        elif comp.get("url"):
            entry["externalReferences"] = [{"type": "website", "url": comp["url"]}]
        components.append(entry)
    seen = set()
    unique = []
    for entry in components:
        if entry["bom-ref"] in seen:
            continue
        seen.add(entry["bom-ref"])
        unique.append(entry)
    deps = [{"ref": root_ref, "dependsOn": [c["bom-ref"] for c in unique]}]
    for comp in comps:
        down = sorted({refs[d] for d in comp["requires"] if d in refs})
        if down:
            deps.append({"ref": refs[comp["key"]], "dependsOn": down})
    return {
        "bomFormat": "CycloneDX",
        "specVersion": SPEC,
        "serialNumber": f"urn:uuid:{serial}",
        "version": 1,
        "metadata": {
            "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", when),
            "tools": {"components": [{"type": "application", "name": "formcad-sbom", "version": "2.0.0"}]},
            "component": {
                "type": "application",
                "bom-ref": root_ref,
                "name": title,
                "version": version,
                "licenses": component_list.licence_entry(licence),
                "properties": [{"name": "formcad:source", "value": source_name}],
            },
        },
        "components": unique,
        "dependencies": deps,
    }


def check(bom):
    problems = []
    for key in ("bomFormat", "specVersion", "serialNumber", "version", "metadata", "components", "dependencies"):
        if key not in bom:
            problems.append(f"missing {key}")
    if bom.get("bomFormat") != "CycloneDX":
        problems.append("bomFormat is not CycloneDX")
    if not re.match(r"^urn:uuid:[0-9a-f-]{36}$", str(bom.get("serialNumber"))):
        problems.append("serialNumber is not a urn:uuid")
    refs = set()
    for comp in bom.get("components", []):
        for key in ("type", "bom-ref", "name", "version"):
            if not comp.get(key):
                problems.append(f"component without {key}: {comp.get('name')}")
        if comp.get("bom-ref") in refs:
            problems.append(f"duplicate bom-ref {comp.get('bom-ref')}")
        refs.add(comp.get("bom-ref"))
        for h in comp.get("hashes", []):
            want = {"SHA-256": 64, "SHA-512": 128}.get(h["alg"])
            if want and (len(h["content"]) != want or not re.fullmatch(r"[0-9a-f]+", h["content"])):
                problems.append(f"bad hash on {comp['name']}")
    root = bom.get("metadata", {}).get("component", {}).get("bom-ref")
    refs.add(root)
    for dep in bom.get("dependencies", []):
        if dep["ref"] not in refs:
            problems.append(f"dependency ref {dep['ref']} is not a component")
        for sub in dep.get("dependsOn", []):
            if sub not in refs:
                problems.append(f"dependsOn {sub} is not a component")
    return problems + component_list.gaps(bom)


PARTS = {
    "engine": ("python", "backend/requirements.lock"),
    "frontend": ("npm", "frontend/package-lock.json"),
    "shell": ("cargo", "src-tauri/Cargo.lock"),
    "kernel": ("worker", "kernel/requirements_kernel.lock"),
    "mesher": ("worker", "mesher/requirements_mesher.lock"),
    "bim": ("worker", "bim/requirements_bim.lock"),
    "energyplus": ("repack", None),
}


def record_of(repo, name, out, given):
    """The record a worker's list describes: the one given, one a build job left beside its output, or the published one of the repository."""
    spec = fcbin.spec_of(name)
    if given:
        return fcbin.load(given)
    for path in sorted(Path(out).glob("*.record.json")):
        record = fcbin.load(path)
        if record.get("program") == spec["program"]:
            return record
    home = Path(repo) / "release" / "formCAD-binaries"
    return fcbin.load(home / spec.get("home", "records") / spec["record"])


def table_of(repo, name):
    spec = fcbin.spec_of(name)
    home = Path(repo) / "release" / "formCAD-binaries"
    return fcbin.load(home / spec.get("home", "templates") / spec.get("libraries", f"libraries-{name}.json"))


def worker_list(repo, name, lock, args, table):
    """The parts list of a separate download: its own release number, its packages, and every compiled file with its hash."""
    record = record_of(repo, name, args.out, args.record)
    if not record.get("targets"):
        return None, None, [f"the record of {name} names no files, so there is nothing to list"]
    comps, problems, sources = [], [], []
    if lock:
        comps, problems = python_components(name, lock, table)
        sources = [lock]
        pinned = (record["source"].get("lock") or {}).get("sha256")
        if pinned != fcbin.sha256_file(lock):
            problems.append(f"{lock} is not the lock of release {record['release']}; give that one with --lock")
    for wheel in (record.get("web") or {}).get("wheels", []):
        package = wheel["path"].rsplit("/", 1)[-1].removesuffix(".whl")
        comps.append({"name": f"{package} (browser part)", "version": wheel["file"].split("-")[1], "ref": f"web/{package}", "url": wheel["url"],
                      "licence": wheel["licence"], "hashes": [("SHA-256", wheel["sha256"])], "requires": [], "key": f"web/{package}"})
    bom = build(name, record["release"], record["licence"], comps, sources[0].name if sources else record["program"], sources, title=record["program"])
    parts = table_of(repo, name)
    problems += [f"{rel} has no row in the library table" for rel in component_list.complete(bom, record, parts, WORKER_CODE)]
    if name in fcbin.REPACKS:
        bom["components"] = [c for c in bom["components"] if c["bom-ref"] != f"{record['program']}/program"]
        bom["dependencies"][0]["dependsOn"] = [c["bom-ref"] for c in bom["components"]]
    return bom, f"{record['program']}-{record['release']}.cdx.json", problems


def app_list(repo, name, kind, path, args, table):
    version = args.version or json.loads((repo / "src-tauri" / "tauri.conf.json").read_text(encoding="utf-8"))["version"]
    problems = []
    if kind == "python":
        comps, problems = python_components(name, path, table)
        comps += runtime_components(repo)
    elif kind == "npm":
        comps = npm_components(path, args.include_dev)
    else:
        comps = cargo_components(path, noticed(repo, "crate"))
    bom = build(name, version, "Apache-2.0", comps, str(path.relative_to(repo)), [path], title=f"formCAD {name}")
    return bom, f"formCAD-v{version}-{name}.cdx.json", problems


def main():
    ap = argparse.ArgumentParser(description="CycloneDX parts list for each part of the app and each worker, from the lock files and the release records")
    ap.add_argument("--repo", default=str(HERE.parents[1]))
    ap.add_argument("--out", required=True)
    ap.add_argument("--version", help="version of the app for the file names; a worker always has the number of its own release")
    ap.add_argument("--component", action="append", choices=list(PARTS))
    ap.add_argument("--lock", help="with one worker: the requirements.lock of the release that is listed")
    ap.add_argument("--record", help="with one worker: its release record, instead of *.record.json in --out or the published record")
    ap.add_argument("--include-dev", action="store_true")
    args = ap.parse_args()
    if (args.lock or args.record) and len(args.component or []) != 1:
        ap.error("--lock and --record need exactly one --component")
    repo = Path(args.repo).resolve()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    table = fcbin.load(repo / "release" / "sbom" / "python-packages.json")
    failed = False
    for name in args.component or list(PARTS):
        kind, source = PARTS[name]
        if kind in ("worker", "repack"):
            bom, filename, problems = worker_list(repo, name, Path(args.lock) if args.lock else source and repo / source, args, table)
        else:
            bom, filename, problems = app_list(repo, name, kind, repo / source, args, table)
        problems += check(bom) if bom else []
        if bom:
            (out / filename).write_text(json.dumps(bom, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            print(f"{filename}: {len(bom['components'])} parts, {sum(len(c.get('components', ())) for c in bom['components'])} files")
        for line in problems[:20]:
            print(f"{name}: {line}")
        if len(problems) > 20:
            print(f"{name}: and {len(problems) - 20} more")
        failed = failed or bool(problems)
    print("parts lists have gaps" if failed else "parts lists are whole")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
