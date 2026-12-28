"""Puts the WebAssembly kernel for a window that runs it by itself into one folder: Pyodide, the packages the kernel worker needs,
the kernel wheel and the worker's Python files. Used by setup/build_android; the result is <out>/kernel-web."""
import argparse
import json
import shutil
import zipfile
from pathlib import Path

from build_web import CDN, FRONT, KERNEL_WHEEL, ROOT, closure, fetch

NEEDED = ["numpy", "scipy"]
RUNTIME = ("pyodide.mjs", "pyodide.asm.js", "pyodide.asm.mjs", "pyodide.asm.wasm", "python_stdlib.zip", "pyodide-lock.json")
SHIM = ("app/web/__init__.py", "app/web/kernel_inproc.py")


def kernel_zip(dest: Path) -> int:
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as z:
        files = sorted((ROOT / "kernel").glob("*.py"))
        for f in files:
            z.write(f, "kernel/%s" % f.name)
        z.writestr("engine/app/__init__.py", "")
        for name in SHIM:
            z.write(ROOT / "backend" / name, "engine/%s" % name)
    return len(files)


def build(out: Path, cache: Path) -> dict:
    core = FRONT / "node_modules" / "pyodide"
    if not core.is_dir():
        raise SystemExit("Run npm install in frontend first (pyodide is a dev dependency).")
    version = json.loads((core / "package.json").read_text())["version"]
    lock = json.loads((core / "pyodide-lock.json").read_text())
    folder = out / "kernel-web"
    shutil.rmtree(folder, ignore_errors=True)
    (folder / "pyodide").mkdir(parents=True)
    (folder / "wheels").mkdir()
    cache.mkdir(parents=True, exist_ok=True)
    for name in RUNTIME:
        if (core / name).is_file():
            shutil.copy2(core / name, folder / "pyodide" / name)
    packages = closure(lock, NEEDED)
    for n in packages:
        rec = lock["packages"][n]
        fetch(CDN % version + rec["file_name"], cache / rec["file_name"], rec.get("sha256", ""))
        shutil.copy2(cache / rec["file_name"], folder / "pyodide" / rec["file_name"])
    wheel = KERNEL_WHEEL[0].rsplit("/", 1)[1]
    fetch(KERNEL_WHEEL[0], cache / wheel, KERNEL_WHEEL[1])
    shutil.copy2(cache / wheel, folder / "wheels" / wheel)
    n = kernel_zip(folder / "kernel.zip")
    manifest = {"pyodide": version, "packages": packages, "wheels": [wheel], "source": KERNEL_WHEEL[0], "sha256": KERNEL_WHEEL[1], "files": n}
    (folder / "kernel-manifest.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    return manifest


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--cache", default=str(ROOT / ".web-cache"))
    a = ap.parse_args()
    made = build(Path(a.out), Path(a.cache))
    size = sum(f.stat().st_size for f in (Path(a.out) / "kernel-web").rglob("*") if f.is_file())
    print("kernel-web ready: Pyodide %s, %s, %.0f MB" % (made["pyodide"], ", ".join(made["packages"]), size / 1e6))


if __name__ == "__main__":
    main()
