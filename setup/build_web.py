"""Assembles frontend/web-public for the browser build: Pyodide and every package the engine needs, self-hosted,
the engine's source as one archive, and the WebAssembly wheels in setup/web-wheels. Then `vite build -c vite.web.config.ts`."""
import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import notices_kernel_web  # noqa: E402

ROOT =Path(__file__).resolve().parent.parent
FRONT = ROOT / "frontend"
OUT = FRONT / "web-public"
CDN = "https://cdn.jsdelivr.net/pyodide/v%s/full/"
NEEDED = ["micropip", "numpy", "scipy", "pydantic", "fastapi", "starlette", "fonttools", "pyclipper", "httpx", "lxml", "shapely", "pillow", "anyio", "pyparsing",
          "typing-extensions", "sqlite3", "python-dateutil"]
PYPI = ["ezdxf==1.4.5", "scikit-fem==12.0.2", "pypdf==7.4.2", "isodate==0.7.2", "lark==1.3.1"]
KERNEL_WHEEL = ("https://yeicor.github.io/OCP.wasm/cadquery-ocp-novtk/cadquery_ocp_novtk-7.9.3.0-cp313-cp313-pyemscripten_2025_0_wasm32.whl",
                "7f1932f34df71bd047c7acca38f4b03e83f05043256f4e968292da5c6c3496b8")
BIM_RECORD = ROOT / "backend" / "app" / "data" / "bim-licence.json"
BIM_PINS = ROOT / "release" / "formCAD-binaries" / "templates" / "web-bim.json"
SKIP = {"__pycache__", "tests"}
HOME_SCREEN = {"name": "FormCAD", "short_name": "FormCAD", "start_url": "./", "scope": "./", "display": "standalone", "orientation": "any",
               "background_color": "#0a0a0a", "theme_color": "#0a0a0a", "icons": [{"src": "favicon.png", "sizes": "256x256", "type": "image/png", "purpose": "any"}]}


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


def bim_part(cache: Path, wheels: Path) -> tuple[Path, str]:
    """Puts the IFC wheels into the page and returns the folder of the worker's Python files and where both came from.
    A BIM release that is on record is the source; until there is one, the pinned wheels of the project and bim/ here."""
    wheels.mkdir(parents=True, exist_ok=True)
    record = json.loads(BIM_RECORD.read_text(encoding="utf-8"))
    web = record.get("web")
    if not web:
        pins = json.loads(BIM_PINS.read_text(encoding="utf-8"))
        for w in pins["wheels"]:
            fetch(pins["base"] + w["file"].replace("+", "%2B"), cache / w["file"], w["sha256"])
            shutil.copy2(cache / w["file"], wheels / (w["name"] + ".whl"))
        return ROOT / "bim", "pinned wheels"
    url = web["url"].format(release=record["release"])
    archive = cache / url.rsplit("/", 1)[1]
    fetch(url, archive, web["sha256"])
    with tempfile.TemporaryDirectory(dir=cache) as tmp:
        with tarfile.open(archive) as bundle:
            bundle.extractall(tmp, filter="data")
        folder = Path(tmp) / web["folder"]
        for f in sorted((folder / "wheels").glob("*.whl")):
            shutil.copy2(f, wheels / f.name)
        source = cache / "bim-web"
        shutil.rmtree(source, ignore_errors=True)
        shutil.copytree(folder / "bim", source)
        notes = wheels / "licences"
        notes.mkdir(exist_ok=True)
        for f in sorted(folder.iterdir()):
            if f.is_file():
                shutil.copy2(f, notes / f.name)
    return source, "release bim-%s" % record["release"]


def engine_zip(dest: Path, bim: Path = ROOT / "bim") -> int:
    n = 0
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted((ROOT / "backend" / "app").rglob("*")):
            rel = f.relative_to(ROOT / "backend")
            if f.is_dir() or SKIP & set(rel.parts) or f.suffix == ".pyc":
                continue
            z.write(f, rel.as_posix())
            n += 1
        for name, folder in (("kernel", ROOT / "kernel"), ("bim", bim)):
            for f in sorted(folder.glob("*.py")):
                z.write(f, "%s/%s" % (name, f.name))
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
    bim, origin = bim_part(cache, ifc)
    files = engine_zip(OUT / "engine.zip", bim)
    manifest = {"pyodide": version, "packages": pkgs, "wheels": sorted(p.name for p in wheels.glob("*.whl")), "ifc": sorted(p.name for p in ifc.glob("*.whl"))}
    (OUT / "web-manifest.json").write_text(json.dumps(manifest, indent=1))
    notices_kernel_web.write(OUT, OUT / notices_kernel_web.NAME)
    (OUT / "app.webmanifest").write_text(json.dumps(HOME_SCREEN, indent=1))
    print("web-public ready: Pyodide %s, %d packages, %d wheels, engine %d files, BIM part from %s" % (version, len(pkgs), len(manifest["wheels"]), files, origin))


if __name__ == "__main__":
    main()
