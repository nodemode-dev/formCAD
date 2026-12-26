#!/usr/bin/env python3
import argparse
import shutil
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import component_list
import fcbin

HERE = Path(__file__).resolve().parent.parent
REPO = "https://github.com/nodemode-dev/formai-binaries"


def pack(args):
    record = fcbin.load(args.record)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    stage_root = Path(args.stage_root)
    work = Path(args.work) if args.work else out / ".verify"
    made = []
    for triple, target in record["targets"].items():
        folder = stage_root / target["folder"]
        if not folder.is_dir():
            print(f"skip {triple}: no staged folder {folder}")
            continue
        for name, want in record["documents"].items():
            if fcbin.sha256_file(folder / name) != want:
                sys.exit(f"{triple}: notice {name} changed since the record was written")
        problems = fcbin.verify_folder(folder, target["files"])
        if problems:
            sys.exit(f"{triple}: staged folder does not match the record: {problems[:3]}")
        archive = out / target["archive"]
        fcbin.reproducible_tar(folder, target["folder"], archive)
        check = work / triple
        fcbin.extract_checked(archive, check)
        problems = fcbin.verify_folder(check / target["folder"], target["files"])
        shutil.rmtree(check)
        if problems:
            sys.exit(f"{triple}: re-extracted archive does not match the record: {problems[:3]}")
        print(f"packed {archive.name} ({archive.stat().st_size} bytes), re-extracted and verified {len(target['files'])} files")
        made.append(archive)
    if not made:
        sys.exit("nothing was packed")
    finish(args, record, out, made)


def finalize(args):
    record = fcbin.load(args.record)
    out = Path(args.out)
    made = [out / t["archive"] for t in record["targets"].values() if (out / t["archive"]).is_file()]
    missing = [t["archive"] for t in record["targets"].values() if not (out / t["archive"]).is_file()]
    if missing:
        sys.exit(f"archives named in the record are missing: {missing}")
    finish(args, record, out, made)


def finish(args, record, out, made):
    kind = fcbin.spec_of(args.kind)
    if args.fetch_sources:
        made.append(build_source_asset(args, record, out))
    if kind.get("web") and (args.fetch_sources or args.web):
        made.append(build_web_asset(args, record, out))
    record_copy = out / kind["record"]
    if Path(args.record).resolve() != record_copy.resolve():
        shutil.copyfile(args.record, record_copy)
    made.append(record_copy)
    lock = Path(args.lock) if args.lock else None
    if lock and lock.is_file():
        if lock.resolve() != (out / "requirements.lock").resolve():
            shutil.copyfile(lock, out / "requirements.lock")
        made.append(out / "requirements.lock")
    app_copy = out / f"app-{kind['record']}"
    write_app_record(kind, record, app_copy)
    made.append(app_copy)
    for path in sorted(out.glob("*.cdx.json")):
        bom = fcbin.load(path)
        if kind.get("libraries"):
            component_list.complete(bom, record, library_table(kind), "Apache-2.0")
            fcbin.dump(path, bom)
        made.append(path)
    sums = {p.name: fcbin.sha256_file(p) for p in sorted(made, key=lambda p: p.name)}
    (out / "SHA256SUMS").write_text("".join(f"{digest}  {name}\n" for name, digest in sums.items()), encoding="utf-8")
    notes = release_notes(kind, record, sums)
    (out / "RELEASE_NOTES.md").write_text(notes, encoding="utf-8")
    print(f"wrote SHA256SUMS ({len(made)} entries) and RELEASE_NOTES.md in {out}")


def library_table(kind):
    return fcbin.load(HERE / kind.get("home", "templates") / kind["libraries"])


def build_source_asset(args, record, out):
    kind = fcbin.spec_of(args.kind)
    release = record["release"]
    name = kind["source_asset"].format(release=release).removesuffix(".tar.gz")
    tree = out / ".source" / name
    if tree.exists():
        shutil.rmtree(tree)
    tree.mkdir(parents=True)
    for item in record["source"]["upstream"]:
        url = item["url"]
        if not url.endswith(fcbin.SOURCE_FILES) or item.get("role") == "binary":
            continue
        target = tree / url.rsplit("/", 1)[-1] if "/archive/" not in url else tree / f"{item['name'].split()[0]}-{item['version']}.tar.gz"
        with urllib.request.urlopen(url, timeout=600) as response, open(target, "wb") as handle:
            shutil.copyfileobj(response, handle)
        digest = fcbin.sha256_file(target)
        if item.get("sha256") and item["sha256"] != digest:
            sys.exit(f"{item['name']}: upstream sha256 {digest} does not match the pin {item['sha256']}")
        item["sha256"] = digest
    fcbin.dump(args.record, record)
    if args.lock:
        shutil.copyfile(args.lock, tree / "requirements.lock")
    here = Path(args.records_dir or Path(args.record).parent).parent
    for extra in ("SOURCES.md", kind.get("offer", "LGPL-OFFER.txt")):
        if extra and (here / extra).is_file():
            shutil.copyfile(here / extra, tree / extra)
    copy_files(args.worker_src, tree / "worker")
    root = HERE.parents[1]
    copy_files([p for p in (root / "setup" / "lib.sh", *sorted((root / "setup").glob(f"*_{args.kind}*")), *sorted((root / args.kind).glob("requirements_*"))) if p.is_file()], tree / "build")
    archive = out / f"{name}.tar.gz"
    fcbin.reproducible_tar(tree, name, archive)
    shutil.rmtree(out / ".source")
    return archive


def copy_files(files, folder):
    for src in files or []:
        folder.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, folder / Path(src).name)


def build_web_asset(args, record, out):
    spec = fcbin.spec_of(args.kind)["web"]
    if not args.worker_src:
        sys.exit("the browser part needs --worker-src, the Python files of the worker")
    parts = fcbin.load(HERE / "templates" / spec["parts"])
    release = record["release"]
    name = spec["folder"].format(release=release)
    tree = out / ".web" / name
    if tree.exists():
        shutil.rmtree(tree)
    (tree / "wheels").mkdir(parents=True)
    listed = []
    for wheel in parts["wheels"]:
        url = parts["base"] + wheel["file"].replace("+", "%2B")
        target = tree / "wheels" / f"{wheel['name']}.whl"
        with urllib.request.urlopen(url, timeout=600) as response, open(target, "wb") as handle:
            shutil.copyfileobj(response, handle)
        digest = fcbin.sha256_file(target)
        if digest != wheel["sha256"]:
            sys.exit(f"{wheel['file']}: sha256 {digest} does not match the pin {wheel['sha256']}")
        listed.append({"path": f"wheels/{wheel['name']}.whl", "file": wheel["file"], "url": url, "sha256": digest, "licence": parts["licence"], "source": parts["source"]})
    fcbin.dump(tree / "wheels.json", listed)
    copy_files(args.worker_src, tree / args.kind)
    copy_files([HERE / "licences" / doc for doc in spec["documents"]] + [HERE / fcbin.offer_name(args.kind)], tree)
    readme = (HERE / "templates" / f"README-{args.kind}-web.md").read_text(encoding="utf-8")
    (tree / "README.md").write_text(readme.format(release=release, version=parts["version"], source=parts["source"]), encoding="utf-8", newline="\n")
    archive = out / spec["asset"].format(release=release)
    fcbin.reproducible_tar(tree, name, archive)
    shutil.rmtree(out / ".web")
    record["web"] = {"asset": archive.name, "folder": name, "sha256": fcbin.sha256_file(archive), "bytes": archive.stat().st_size, "licence": parts["licence"], "wheels": listed}
    fcbin.dump(args.record, record)
    print(f"packed {archive.name} ({archive.stat().st_size} bytes), {len(listed)} wheels and {len(args.worker_src)} files of the worker")
    return archive


SYSTEMS = {
    "aarch64-apple-darwin": "macOS on Apple silicon",
    "x86_64-apple-darwin": "macOS on Intel",
    "x86_64-unknown-linux-gnu": "Linux, 64-bit Intel or AMD",
    "x86_64-pc-windows-msvc": "Windows, 64-bit Intel or AMD",
}


def asset_purpose(kind, record, name):
    for triple, target in record["targets"].items():
        if name == target.get("archive"):
            return f"the program for {SYSTEMS[triple]}"
    if name == kind["source_asset"].format(release=record["release"]):
        return "source code of the parts whose licence asks for it"
    if name.endswith(".cdx.json"):
        return "parts list (CycloneDX) with licences and hashes"
    if name.startswith("app-"):
        return "the file list FormCAD ships and checks against"
    if name == kind["record"]:
        return "the full release record: every file, its hash and where its source is"
    if name == "requirements.lock":
        return "the pinned Python packages of the build"
    return "the part for FormCAD in a browser" if kind.get("web") else "release file"


def release_notes(kind, record, assets):
    tag = f"{kind['tag']}-{record['release']}"
    lines = [
        f"# {kind.get('title', kind['program'])} {record['release']}",
        "",
        f"A separate program that FormCAD downloads when you ask for it and checks file by file. You need nothing from this page unless you install it by hand or want the source.",
        "",
        f"Tag `{tag}`. Licence: {record['licence']}.",
        "",
    ]
    changes = HERE / "notes" / f"{tag}.md"
    if changes.is_file():
        lines += ["## What changed", "", changes.read_text(encoding="utf-8").strip(), ""]
    lines += ["## Assets", ""]
    hashes = assets if isinstance(assets, dict) else {}
    lines += [f"- `{a}`: {asset_purpose(kind, record, a)}" + (f", sha256 `{hashes[a]}`" if a in hashes else "") for a in sorted(assets)]
    source = [
        "## Source and written offer",
        "",
        f"The source asset `{kind['source_asset'].format(release=record['release'])}` and `requirements.lock` are on this same release page. The written offer is in `{kind.get('offer', 'LGPL-OFFER.txt')}` and in `THIRD-PARTY-NOTICES.txt` inside every archive. This release and its source asset stay available for at least three years after the last distribution of this build. A published tag is never replaced.",
    ]
    if "keep" in kind:
        official = [i for i in record["source"]["upstream"] if i.get("role") == "binary"]
        source = [
            "## Where the files come from",
            "",
            f"Every archive holds unmodified files of the official release archives listed below (name, size and SHA-256 are pinned in the record), with the notices of this repository added. Nothing is rebuilt. The source of the LGPL parts named in `THIRD-PARTY-NOTICES.txt` is the source asset `{kind['source_asset'].format(release=record['release'])}` on this same release page, kept for at least three years after the last distribution of this build. A published tag is never replaced.",
            "",
        ] + [f"- `{i['triple']}`: {i['url']} ({i['bytes']} bytes, sha256 `{i['sha256']}`)" for i in official]
    lines += [
        "",
        "## Verify",
        "",
        "Check the files you downloaded with `sha256sum --ignore-missing -c SHA256SUMS`; the list names every file of this release. When the `formcad-sign` workflow has run for this tag, `gh attestation verify SHA256SUMS --repo nodemode-dev/formai-binaries` proves that the list was signed there. FormCAD checks every file of an archive against its shipped record before it places anything.",
        "",
        *source,
        "",
        "## Platforms",
        "",
    ]
    for triple, target in record["targets"].items():
        lines.append(f"- `{triple}`: {len(target['files'])} files, minimum OS {target.get('minimum_os') or 'not recorded'}")
    return "\n".join(lines) + "\n"


def app_record(args):
    rows = write_app_record(fcbin.spec_of(args.kind), fcbin.load(args.record), args.out)
    print(f"wrote {args.out} with {rows} file rows")


def write_app_record(kind, record, out):
    flat = {
        "schema": 1,
        "program": kind["program"],
        "release": record["release"],
        "licence": record["licence"],
        "source": REPO,
        "url": f"{REPO}/releases/download/{kind['tag']}-{{release}}/{kind['asset']}",
        "folder": kind["folder"],
        "triples": list(fcbin.TRIPLES),
        "files": [],
    }
    for triple, target in record["targets"].items():
        for entry in target["files"]:
            row = {"triple": triple, "path": entry["path"], "sha256": entry["sha256"]}
            if "keep" in kind:
                row["bytes"] = entry["bytes"]
                if entry.get("link"):
                    row["link"] = entry["link"]
            flat["files"].append(row)
    web = record.get("web")
    if web:
        flat["web"] = {"url": f"{REPO}/releases/download/{kind['tag']}-{{release}}/{kind['web']['asset']}", **{k: web[k] for k in ("folder", "sha256", "bytes", "licence")}}
    fcbin.dump(out, flat)
    return len(flat["files"])


def check(args):
    record = fcbin.load(args.record)
    out = Path(args.out)
    sums = {}
    for line in (out / "SHA256SUMS").read_text(encoding="utf-8").splitlines():
        digest, name = line.split("  ", 1)
        sums[name] = digest
    bad = []
    for name, digest in sums.items():
        if not (out / name).is_file():
            bad.append(f"{name} is listed and missing")
        elif fcbin.sha256_file(out / name) != digest:
            bad.append(name)
    for path in sorted(p for p in out.iterdir() if p.is_file() and not p.name.startswith(".")):
        if path.name not in sums and path.name not in ("SHA256SUMS", "RELEASE_NOTES.md"):
            bad.append(f"{path.name} is not in SHA256SUMS")
        if path.name.endswith(".cdx.json"):
            bad += [f"{path.name}: {gap}" for gap in component_list.gaps(fcbin.load(path))]
            if fcbin.spec_of(args.kind).get("libraries"):
                bad += [f"no licence row for {rel}" for rel in component_list.works(record, library_table(fcbin.spec_of(args.kind)))[1]]
    for triple, target in record["targets"].items():
        archive = out / target["archive"]
        if not archive.is_file():
            continue
        work = out / ".check" / triple
        fcbin.extract_checked(archive, work)
        bad += [f"{triple}: {p}" for p in fcbin.verify_folder(work / target["folder"], target["files"])]
        shutil.rmtree(work)
    if bad:
        sys.exit("check failed: " + "; ".join(bad[:5]))
    print(f"check passed: {len(sums)} checksums and every archive match the record")


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("pack", "finalize", "app-record", "check"):
        p = sub.add_parser(name)
        p.add_argument("--kind", choices=fcbin.all_kinds(), required=True)
        p.add_argument("--record", required=True)
        p.add_argument("--out", required=True)
        if name in ("pack", "finalize"):
            if name == "pack":
                p.add_argument("--stage-root", required=True)
                p.add_argument("--work")
            p.add_argument("--lock")
            p.add_argument("--records-dir")
            p.add_argument("--fetch-sources", action="store_true")
            p.add_argument("--web", action="store_true", help="also pack the browser part, which downloads its pinned wheels (--fetch-sources does it too)")
            p.add_argument("--worker-src", nargs="*")
    args = ap.parse_args()
    {"pack": pack, "finalize": finalize, "app-record": app_record, "check": check}[args.cmd](args)


if __name__ == "__main__":
    main()
