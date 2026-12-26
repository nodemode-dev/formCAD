#!/usr/bin/env python3
"""Writes python-packages.json: licence, needs and file hashes of every package in the four lock files, read from PyPI."""
import argparse
import json
import re
import sys
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
OUT = HERE / "python-packages.json"
LOCKS = {
    "engine": "backend/requirements.lock",
    "kernel": "kernel/requirements_kernel.lock",
    "mesher": "mesher/requirements_mesher.lock",
    "bim": "bim/requirements_bim.lock",
}
PLATFORMS = re.compile(r"^(any|manylinux\w*_x86_64|macosx_\w+_(arm64|x86_64|universal2)|win_amd64)$")
CLASSIFIERS = {
    "MIT License": "MIT",
    "Apache Software License": "Apache-2.0",
    "ISC License (ISCL)": "ISC",
    "Mozilla Public License 2.0 (MPL 2.0)": "MPL-2.0",
    "Python Software Foundation License": "PSF-2.0",
    "GNU Lesser General Public License v3 or later (LGPLv3+)": "LGPL-3.0-or-later",
}
# Read in the licence files of the package, because its metadata names no single licence. "BSD License" alone does not say which one.
READ = {
    "anytree": "Apache-2.0",
    "bcf-client": "GPL-3.0-or-later",
    "blake3": "CC0-1.0 OR Apache-2.0",
    "colorama": "BSD-3-Clause",
    "ipython-pygments-lexers": "BSD-3-Clause",
    "isodate": "BSD-3-Clause",
    "itsdangerous": "BSD-3-Clause",
    "jinja2": "BSD-3-Clause",
    "lib3mf": "BSD-3-Clause",
    "mpmath": "BSD-3-Clause",
    "netgen-mesher": "LGPL-2.1-only",
    "netgen-occt": "LGPL-2.1-only WITH OCCT-exception-1.0",
    "ocpsvg": "Apache-2.0",
    "odfpy": "Apache-2.0",
    "prompt-toolkit": "BSD-3-Clause",
    "pyopengl": "BSD-3-Clause",
    "pypdfium2": "BSD-3-Clause OR Apache-2.0",
    "scikit-fem": "BSD-3-Clause",
    "scipy": "BSD-3-Clause",
    "sympy": "BSD-3-Clause",
    "traitlets": "BSD-3-Clause",
    "uvloop": "MIT OR Apache-2.0",
}
SPDX_WORD = re.compile(r"^(?:AND|OR|WITH|\(|\)|[A-Za-z0-9]+(?:[.-][A-Za-z0-9]+)*)$")


def norm(name):
    return re.sub(r"[-_.]+", "-", name).lower()


def pins(path):
    found = {}
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        match = re.match(r"^([A-Za-z0-9_.\-]+)==([^\s;\\]+)", line)
        if match:
            found[norm(match.group(1))] = match.group(2)
    return found


def hashes_in(path):
    found, current = {}, None
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        match = re.match(r"^([A-Za-z0-9_.\-]+)==", line)
        if match:
            current = norm(match.group(1))
        if current:
            found.setdefault(current, set()).update(re.findall(r"--hash=sha256:([0-9a-f]{64})", line))
    return found


def usable(filename):
    if not filename.endswith(".whl"):
        return False
    python, abi, platform = filename[:-4].split("-")[-3:]
    versions = python.split(".")
    right_python = bool({"cp312", "py312", "py3"} & set(versions)) or (abi == "abi3" and any(re.fullmatch(r"cp3(\d|1[0-2])", v) for v in versions))
    return right_python and any(PLATFORMS.match(p) for p in platform.split("."))


def licence_of(name, info):
    if name in READ:
        return READ[name]
    stated = (info.get("license_expression") or "").strip()
    if stated:
        return stated
    named = {CLASSIFIERS.get(c.rsplit("::", 1)[-1].strip()) for c in info.get("classifiers") or [] if c.startswith("License ::")} - {None}
    if len(named) == 1:
        return named.pop()
    short = (info.get("license") or "").strip()
    if re.fullmatch(r"[A-Za-z]+(-[0-9A-Za-z.]+)*", short) and short.upper() not in ("UNKNOWN", "BSD", "GPL", "LGPL"):
        return short
    return {"Apache 2.0": "Apache-2.0", "Apache License 2.0": "Apache-2.0", "MIT License": "MIT"}.get(short)


def row(name, version, allowed):
    with urllib.request.urlopen(f"https://pypi.org/pypi/{name}/{version}/json", timeout=60) as answer:
        data = json.load(answer)
    wheels = [u for u in data["urls"] if usable(u["filename"])]
    files = wheels or [u for u in data["urls"] if u["packagetype"] == "sdist"]
    if allowed is not None:
        files = [u for u in files if u["digests"]["sha256"] in allowed]
    needs = sorted({norm(re.match(r"[A-Za-z0-9_.\-]+", r).group(0)) for r in data["info"].get("requires_dist") or [] if "extra ==" not in r})
    return {
        "name": data["info"]["name"],
        "version": version,
        "licence": licence_of(name, data["info"]),
        "needs": needs,
        "files": {u["filename"]: u["digests"]["sha256"] for u in sorted(files, key=lambda u: u["filename"])},
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--repo", default=str(REPO))
    ap.add_argument("--out", default=str(OUT))
    args = ap.parse_args()
    table, gaps, known = {}, [], {}
    for part, lock in LOCKS.items():
        path = Path(args.repo) / lock
        allowed = hashes_in(path)
        table[part] = {}
        for name, version in sorted(pins(path).items()):
            strict = allowed.get(name) or None
            found = known.get((name, version)) if strict is None else None
            found = found or row(name, version, strict)
            if strict is None:
                known[(name, version)] = found
            table[part][name] = found
            if not found["licence"] or not all(SPDX_WORD.match(w) for w in re.findall(r"\(|\)|[^\s()]+", found["licence"])):
                gaps.append(f"{part}: {name} {version} states no single licence ({found['licence']}); read its files and add it to READ")
            if not found["files"]:
                gaps.append(f"{part}: {name} {version} has no file for Python 3.12 on our platforms")
    if gaps:
        sys.exit("\n".join(gaps))
    Path(args.out).write_text(json.dumps(table, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {args.out}: " + ", ".join(f"{k} {len(v)}" for k, v in table.items()))


if __name__ == "__main__":
    main()
