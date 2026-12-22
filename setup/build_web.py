"""Assembles frontend/web-public for the browser build: Pyodide and every package the engine needs, self-hosted,
the engine's source as one archive, and the WebAssembly wheels in setup/web-wheels. Then `vite build -c vite.web.config.ts`."""
import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FRONT = ROOT / "frontend"
OUT = FRONT / "web-public"
CDN = "https://cdn.jsdelivr.net/pyodide/v%s/full/"
NEEDED = ["micropip", "numpy", "scipy", "pydantic", "fastapi", "starlette", "fonttools", "pyclipper", "httpx", "lxml", "shapely", "pillow", "anyio", "pyparsing",
          "typing-extensions", "sqlite3", "python-dateutil"]
PYPI = ["ezdxf==1.4.5", "scikit-fem==12.0.2", "pypdf==6.1.1", "isodate==0.7.2", "lark==1.3.1"]
KERNEL_WHEEL = ("https://yeicor.github.io/OCP.wasm/cadquery-ocp-novtk/cadquery_ocp_novtk-7.9.3.0-cp313-cp313-pyemscripten_2025_0_wasm32.whl",
                "7f1932f34df71bd047c7acca38f4b03e83f05043256f4e968292da5c6c3496b8")
IFC_BASE = "https://ifcopenshell.github.io/wasm-wheels/modular/0.9.1%2Ba963c38/"
IFC_TAIL = "-0.9.1+a963c38-cp313-cp313-pyemscripten_2025_0_wasm32.whl"
IFC_PURE = "-0.9.1+a963c38-py3-none-any.whl"
IFC_WHEELS = {
    "ifcopenshell_pure_python": "31241f65e0b92274fb0e7d7972af6ab8d1a590169d2e7ae79768d9e314307771",
    "ifcopenshell": "c6471ffda789e534a3a86291071726b72170d97cb5ecb6e67559dfe5546e54b0",
    "ifcopenshell_geometry_kernel_opencascade": "5a6e4d66420b9ffe0dbffba1c36999fe714de79d565927d6468575e925ec3046",
    "ifcopenshell_geometry_mapping_ifc2x3": "67ceeb6195dc53003801716bc19a6b562f832ffe1e4f5302ffaeb8dd2c246ff8",
    "ifcopenshell_geometry_mapping_ifc4": "833ff774a80fcdc45121a35b2f31252b740a633a233602eac4b95b0b540492e4",
    "ifcopenshell_geometry_mapping_ifc4x3_add2": "18a27e8ec69910f8f04d8b54780d940bad1dc8bf62eb2907a0df2017a221d910",
    "ifcopenshell_parse_schema_ifc2x3": "b189566c4cae71540161e14ec3ff5d7132e0fd4c161c4b9da2479cb13a15edc8",
    "ifcopenshell_parse_schema_ifc4": "a996cf0041c366b0ddc407406c94c7f0ea9c2ba0ddae05e58aa2b62c97bea3fd",
    "ifcopenshell_parse_schema_ifc4x3_add2": "cafc3e719c5e88c13669c8d7ea24157a2c9236885e113be6b260323711d25d76",
}
SKIP = {"__pycache__", "tests"}


def fetch(url: str, dest: Path, sha: str = "") -> None:
    if dest.exists() and (not sha or hashlib.sha256(dest.read_bytes()).hexdigest() == sha):
        return
    with urllib.request.urlopen(url, timeout=300) as r:
        data = r.read()
    if sha and hashlib.sha256(data).hexdigest() != sha:
        raise SystemExit("checksum mismatch for %s" % url)
    dest.write_bytes(data)


def closure(lock: dict, names: list) -> list:
    pk = {k.lower().replace("_", "-"): v for k, v in lock["packages"].items()}
    lock["packages"] = pk
    seen, todo = [], list(names)
    while todo:
        n = todo.pop().lower().replace("_", "-")
        if n in seen or n not in pk:
            continue
        seen.append(n)
        todo.extend(pk[n].get("depends", []))
    return sorted(seen)


def engine_zip(dest: Path) -> int:
    n = 0
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted((ROOT / "backend" / "app").rglob("*")):
            rel = f.relative_to(ROOT / "backend")
            if f.is_dir() or SKIP & set(rel.parts) or f.suffix == ".pyc":
                continue
            z.write(f, rel.as_posix())
            n += 1
        for folder in ("kernel", "bim"):
            for f in sorted((ROOT / folder).glob("*.py")):
                z.write(f, "%s/%s" % (folder, f.name))
                n += 1
    return n


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", default=str(ROOT / ".web-cache"))
    a = ap.parse_args()
    core = FRONT / "node_modules" / "pyodide"
    if not core.is_dir():
        raise SystemExit("Run npm install in frontend first (pyodide is a dev dependency).")
    version = json.loads((core / "package.json").read_text())["version"]
    lock = json.loads((core / "pyodide-lock.json").read_text())
    if OUT.exists():
        shutil.rmtree(OUT)
    shutil.copytree(FRONT / "public", OUT)
    py = OUT / "pyodide"
    py.mkdir()
    for f in core.iterdir():
        if f.suffix in (".mjs", ".js", ".wasm", ".zip", ".json") and not f.name.endswith(".d.ts"):
            shutil.copy2(f, py / f.name)
    cache = Path(a.cache)
    cache.mkdir(parents=True, exist_ok=True)
    pkgs = closure(lock, NEEDED)
    for n in pkgs:
        rec = lock["packages"][n]
        fetch(CDN % version + rec["file_name"], cache / rec["file_name"], rec.get("sha256", ""))
        shutil.copy2(cache / rec["file_name"], py / rec["file_name"])
    wheels = OUT / "wheels"
    wheels.mkdir()
    for f in sorted((ROOT / "setup" / "web-wheels").glob("*.whl")):
        shutil.copy2(f, wheels / f.name)
    kname = KERNEL_WHEEL[0].rsplit("/", 1)[1]
    fetch(KERNEL_WHEEL[0], cache / kname, KERNEL_WHEEL[1])
    shutil.copy2(cache / kname, wheels / kname)
    subprocess.run([sys.executable, "-m", "pip", "download", "--no-deps", "--only-binary", ":all:", "--python-version", "3.13", "--platform", "any", "--implementation", "py", "-q", "-d", str(cache / "pypi"), *PYPI], check=True)
    for f in sorted((cache / "pypi").glob("*.whl")):
        if any(f.name.lower().startswith(p.split("==")[0].replace("-", "_") + "-") for p in PYPI):
            shutil.copy2(f, wheels / f.name)
    ifc = OUT / "wheels" / "ifc"
    ifc.mkdir()
    for name, sha in IFC_WHEELS.items():
        file = name + (IFC_PURE if name.endswith("pure_python") else IFC_TAIL)
        fetch(IFC_BASE + file.replace("+", "%2B"), cache / file, sha)
        shutil.copy2(cache / file, ifc / (name + ".whl"))
    files = engine_zip(OUT / "engine.zip")
    manifest = {"pyodide": version, "packages": pkgs, "wheels": sorted(p.name for p in wheels.glob("*.whl")), "ifc": sorted(p.name for p in ifc.glob("*.whl"))}
    (OUT / "web-manifest.json").write_text(json.dumps(manifest, indent=1))
    print("web-public ready: Pyodide %s, %d packages, %d wheels, engine %d files" % (version, len(pkgs), len(manifest["wheels"]), files))


if __name__ == "__main__":
    main()
