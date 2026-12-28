"""Looks up every locked package of the engine, the three workers and the desktop shell in the public advisory databases:
Python packages through pip-audit, Rust packages at osv.dev. npm audit covers the interface.

    python setup/audit_packages.py [engine kernel mesher bim shell]

Fails on an advisory that setup/known_advisories.json does not explain. pip-audit reads the lock for the system it runs on, so a
package only another system needs is left out."""
import json
import subprocess
import sys
import tomllib
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KNOWN = ROOT / "setup" / "known_advisories.json"
OSV = "https://api.osv.dev/v1/"
LOCKS = {
    "engine": ("backend/requirements.lock", "--require-hashes"),
    "kernel": ("kernel/requirements_kernel.lock", "--no-deps"),
    "mesher": ("mesher/requirements_mesher.lock", "--no-deps"),
    "bim": ("bim/requirements_bim.lock", "--no-deps"),
    "shell": ("src-tauri/Cargo.lock", None),
}


def python_report(lock, how):
    done = subprocess.run([sys.executable, "-m", "pip_audit", "-r", str(ROOT / lock), how, "--disable-pip", "--progress-spinner", "off", "-f", "json"], capture_output=True, text=True, timeout=300)
    try:
        return json.loads(done.stdout)["dependencies"]
    except (ValueError, KeyError):
        sys.exit(f"pip-audit gave no answer for {lock}:\n{done.stderr.strip()[-2000:]}")


def ask(path, body=None):
    request = urllib.request.Request(OSV + path, json.dumps(body).encode() if body else None, {"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=60) as answer:
        return json.load(answer)


def rust_report(lock):
    crates = [p for p in tomllib.loads((ROOT / lock).read_text(encoding="utf-8"))["package"] if "source" in p]
    answers = ask("querybatch", {"queries": [{"package": {"name": p["name"], "ecosystem": "crates.io"}, "version": p["version"]} for p in crates]})["results"]
    out = []
    for crate, answer in zip(crates, answers, strict=True):
        vulns = []
        for item in answer.get("vulns", []):
            full = ask("vulns/" + item["id"])
            if any((a.get("database_specific") or {}).get("informational") == "unmaintained" for a in full["affected"]):
                continue
            fixed = {e["fixed"] for a in full["affected"] for r in a.get("ranges", []) for e in r["events"] if "fixed" in e}
            vulns.append({"id": full["id"], "aliases": full.get("aliases", []), "fix_versions": sorted(fixed)})
        out.append({"name": crate["name"], "version": crate["version"], "vulns": vulns})
    return out


def judge(found, known):
    """found: part to its packages with their advisories. Returns what has to be done and what is worth knowing, one line each."""
    problems, notes, seen = [], [], set()
    for part, packages in found.items():
        for package in packages:
            if package.get("skip_reason"):
                problems.append(f"{part}: {package['name']} was not checked: {package['skip_reason']}")
            for item in package.get("vulns", []):
                names = {item["id"], *item.get("aliases", [])}
                row = next((k for k in known if k["id"] in names and k["package"] == package["name"].lower() and part in k["where"]), None)
                fixed = ", ".join(item.get("fix_versions") or [])
                what = f"{part}: {package['name']} {package['version']} has {item['id']}" + (f", fixed in {fixed}" if fixed else ", not fixed yet")
                if row is None:
                    problems.append(what)
                elif (row["id"], part) not in seen:
                    notes.append(f"{what}; {'accepted for now' if row.get('accepted') else 'it does not reach FormCAD'}: {row['reason']}")
                if row:
                    seen.add((row["id"], part))
    notes += [f"{part}: {row['id']} is no longer reported; remove its row" for row in known for part in row["where"] if part in found and (row["id"], part) not in seen]
    return problems, notes


def main():
    parts = sys.argv[1:] or list(LOCKS)
    if set(parts) - set(LOCKS):
        sys.exit("usage: audit_packages.py [" + " ".join(LOCKS) + "]")
    found = {part: python_report(*LOCKS[part]) if LOCKS[part][1] else rust_report(LOCKS[part][0]) for part in parts}
    problems, notes = judge(found, json.loads(KNOWN.read_text(encoding="utf-8"))["advisories"])
    for part, packages in found.items():
        print(f"{part}: {len(packages)} packages checked")
    print("\n".join(["", *notes, ""]) if notes else "")
    print("\n".join(problems) or "no other advisory")
    sys.exit(1 if problems else 0)


if __name__ == "__main__":
    main()
