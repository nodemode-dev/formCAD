#!/usr/bin/env python3
import argparse
import shutil
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fcbin

UPSTREAM = {
    "kernel": [
        {
            "name": "OpenCascade Technology",
            "version": "8.0.1",
            "licence": "LGPL-2.1-only WITH OCCT-exception-1.0",
            "url": "https://github.com/Open-Cascade-SAS/OCCT/archive/refs/tags/V8_0_1.tar.gz",
            "sha256": None,
        },
        {
            "name": "cadquery-ocp-novtk",
            "version": "8.0.1.1.0",
            "licence": "Apache-2.0",
            "url": "https://pypi.org/project/cadquery-ocp-novtk/8.0.1.1.0/",
            "sha256": None,
        },
    ],
    "mesher": [
        {
            "name": "Netgen",
            "version": "6.2.2608",
            "licence": "LGPL-2.1-only",
            "url": "https://github.com/NGSolve/netgen/archive/refs/tags/v6.2.2608.tar.gz",
            "sha256": None,
        },
        {
            "name": "OpenCascade Technology (netgen-occt build)",
            "version": "7.8.1",
            "licence": "LGPL-2.1-only WITH OCCT-exception-1.0",
            "url": "https://github.com/Open-Cascade-SAS/OCCT/archive/refs/tags/V7_8_1.tar.gz",
            "sha256": None,
        },
    ],
    "bim": [
        {
            "name": "IfcOpenShell (ifcopenshell)",
            "version": "0.9.0.post1",
            "licence": "LGPL-3.0-or-later, GPL-3.0-or-later for the plugins with CGAL compiled in",
            "url": "https://github.com/IfcOpenShell/IfcOpenShell/archive/refs/tags/ifcopenshell-python-0.9.0post1.tar.gz",
            "sha256": None,
        },
        {
            "name": "IfcOpenShell (ifctester, bcf-client, ifcdiff, ifcclash, ifccsv)",
            "version": "0.9.0",
            "licence": "LGPL-3.0-or-later, GPL-3.0 for bcf-client",
            "url": "https://github.com/IfcOpenShell/IfcOpenShell/archive/refs/tags/ifcopenshell-python-0.9.0.tar.gz",
            "sha256": None,
        },
        {
            "name": "IfcOpenShell (browser wheels)",
            "version": "0.9.1+a963c38",
            "licence": "LGPL-3.0-or-later",
            "url": "https://github.com/IfcOpenShell/IfcOpenShell/archive/a963c382789a188734c5a334a2ee59f77586081f.tar.gz",
            "sha256": None,
        },
        {
            "name": "OpenCascade Technology (build inside the ifcopenshell wheel)",
            "version": "7.8.1",
            "licence": "LGPL-2.1-only WITH OCCT-exception-1.0",
            "url": "https://github.com/Open-Cascade-SAS/OCCT/archive/refs/tags/V7_8_1.tar.gz",
            "sha256": None,
        },
        {
            "name": "CGAL (Linux and macOS)",
            "version": "5.6.3",
            "licence": "GPL-3.0-or-later AND LGPL-3.0-or-later",
            "url": "https://github.com/CGAL/cgal/archive/refs/tags/v5.6.3.tar.gz",
            "sha256": None,
        },
        {
            "name": "CGAL (Windows)",
            "version": "5.5.5",
            "licence": "GPL-3.0-or-later AND LGPL-3.0-or-later",
            "url": "https://github.com/CGAL/cgal/archive/refs/tags/v5.5.5.tar.gz",
            "sha256": None,
        },
        {
            "name": "GMP",
            "version": "6.3.0",
            "licence": "LGPL-3.0-or-later OR GPL-2.0-or-later",
            "url": "https://ftp.gnu.org/gnu/gmp/gmp-6.3.0.tar.xz",
            "sha256": None,
        },
        {
            "name": "MPFR",
            "version": "3.1.6",
            "licence": "LGPL-3.0-or-later",
            "url": "https://ftp.gnu.org/gnu/mpfr/mpfr-3.1.6.tar.xz",
            "sha256": None,
        },
        {
            "name": "MPIR (Windows, the wheel does not say which version)",
            "version": "3.0.0",
            "licence": "LGPL-3.0-or-later",
            "url": "https://github.com/wbhart/mpir/archive/refs/tags/mpir-3.0.0.tar.gz",
            "sha256": None,
        },
        {
            "name": "GEOS",
            "version": "3.14.1",
            "licence": "LGPL-2.1-or-later",
            "url": "https://github.com/libgeos/geos/archive/refs/tags/3.14.1.tar.gz",
            "sha256": None,
        },
        {
            "name": "OpenCOLLADA (the wheel does not say which version)",
            "version": "1.6.68",
            "licence": "MIT",
            "url": "https://github.com/KhronosGroup/OpenCOLLADA/archive/refs/tags/v1.6.68.tar.gz",
            "sha256": None,
        },
        {
            "name": "libxml2",
            "version": "2.13.8",
            "licence": "MIT",
            "url": "https://download.gnome.org/sources/libxml2/2.13/libxml2-2.13.8.tar.xz",
            "sha256": None,
        },
        {
            "name": "RocksDB (Linux and macOS)",
            "version": "10.4.2",
            "licence": "Apache-2.0 OR GPL-2.0-only",
            "url": "https://github.com/facebook/rocksdb/archive/refs/tags/v10.4.2.tar.gz",
            "sha256": None,
        },
        {
            "name": "Boost (Linux and macOS)",
            "version": "1.86.0",
            "licence": "BSL-1.0",
            "url": "https://archives.boost.io/release/1.86.0/source/boost_1_86_0.tar.gz",
            "sha256": None,
        },
        {
            "name": "Boost (Windows)",
            "version": "1.92.0",
            "licence": "BSL-1.0",
            "url": "https://archives.boost.io/release/1.92.0/source/boost_1_92_0.tar.gz",
            "sha256": None,
        },
    ],
    "dwg": [
        {
            "name": "LibreDWG",
            "version": "0.14",
            "licence": "GPL-3.0-or-later",
            "url": "https://ftp.gnu.org/gnu/libredwg/libredwg-0.14.tar.xz",
            "sha256": "62ebb73b984f865960f20ed26619ea5f8789d5e3fd088fa40a2598384da81275",
        },
    ],
}

GATES = {
    "kernel": {
        "forbidden_names": ["libx264*", "libx265*", "libavcodec*", "libgpl*"],
        "needs_review": ["libfreeimage*", "libraw*", "libjasper*", "libquadmath*", "libgfortran*", "libgomp*"],
        "note": "review entries are bundled by the OpenCascade wheel or by numpy, scipy and scikit-learn wheels; each needs its licence text and source location in THIRD-PARTY-NOTICES.txt before a release is published",
    },
    "mesher": {
        "forbidden_names": ["libx264*", "libgpl*"],
        "needs_review": ["libGLU*", "libXmu*", "libXt*", "ng_mpich*", "ng_openmpi*", "libnggui*", "libtogl*"],
        "note": "Netgen's wheel carries its GUI and MPI pieces; the mesher never uses them and the freeze script excludes the GUI modules",
    },
    "bim": {
        "forbidden_names": ["libx264*", "libx265*", "libavcodec*"],
        "needs_review": ["ifcopenshell_geometry_kernel_cgal*.dll", "ifcopenshell_geometry_svgfill.dll"],
        "note": "the whole archive is GPL-3.0-or-later (bcf-client and the plugins with CGAL compiled in); it is a separate program the app downloads on request and never links; SHARED-LIBRARIES.txt in each archive names the work, licence and source of every library file; the Windows plugins hold MPIR and MPFR in versions the wheel does not name",
    },
    "dwg": {
        "forbidden_names": ["libx264*", "libavcodec*"],
        "needs_review": ["libiconv*", "libpcre2*", "libxml2*"],
        "note": "LibreDWG's dwg2dxf and dxf2dwg, GPL-3.0-or-later, run as separate programs; the app never links them",
    },
}


def repack(args):
    spec = fcbin.REPACKS[args.kind]
    path = Path(args.record)
    record = fcbin.load(path) if path.is_file() else {}
    upstream = [dict(i) for i in ((record.get("source") or {}).get("upstream") or spec["upstream"])]
    item = next((i for i in upstream if i.get("role") == "binary" and i.get("triple") == args.triple), None)
    if item is None:
        sys.exit(f"the record names no official archive for {args.triple}")
    if args.release.split("-")[0] != item["version"]:
        sys.exit(f"the pinned archives are of {spec['program']} {item['version']}, not {args.release}")
    archive = Path(args.upstream_archive) if args.upstream_archive else None
    if archive is None:
        if not args.fetch:
            sys.exit("give --upstream-archive (the official archive) or --fetch FOLDER to download it")
        archive = Path(args.fetch) / item["url"].rsplit("/", 1)[-1]
        if not archive.is_file():
            archive.parent.mkdir(parents=True, exist_ok=True)
            with urllib.request.urlopen(item["url"], timeout=600) as response, open(archive, "wb") as handle:
                shutil.copyfileobj(response, handle)
    if not archive.is_file():
        sys.exit(f"{archive} is not a file")
    digest, size = fcbin.sha256_file(archive), archive.stat().st_size
    if item.get("sha256") and (digest != item["sha256"] or size != item.get("bytes", size)):
        sys.exit(f"{archive.name} does not match its pin (sha256 {digest}, {size} bytes)")
    item["sha256"], item["bytes"] = digest, size
    stage = Path(args.stage)
    if stage.exists() and any(stage.iterdir()):
        sys.exit(f"{stage} must be empty or absent, it is filled from the official archive")
    stage.mkdir(parents=True, exist_ok=True)
    count = fcbin.copy_upstream(archive, item["top"], spec["keep"], stage)
    fcbin.write_notices(args.kind, stage, args.release, args.triple, Path(__file__).resolve().parent.parent)
    args.library_dir = args.library_dir or "."
    args.minimum_os = args.minimum_os or spec["minimum_os"].get(args.triple)
    args.toolchain = args.toolchain or f"official release build, {item['url'].rsplit('/', 1)[-1]}"
    args.verification = args.verification or f"official archive matched its pinned sha256 and size; {count} files copied unmodified, notices added"
    print(f"staged {count} files of {archive.name} into {stage}")
    return upstream


def main():
    ap = argparse.ArgumentParser(description="record a staged build for one platform triple")
    ap.add_argument("--kind", choices=fcbin.all_kinds(), required=True)
    ap.add_argument("--record", required=True)
    ap.add_argument("--triple", choices=fcbin.TRIPLES, required=True)
    ap.add_argument("--stage", required=True, help="the archive folder, already holding the program, its library folder and the notices")
    ap.add_argument("--release", required=True, type=fcbin.release_arg)
    ap.add_argument("--lock", help="requirements.lock of the build")
    ap.add_argument("--library-dir", default=None)
    ap.add_argument("--minimum-os", default=None)
    ap.add_argument("--toolchain", default="")
    ap.add_argument("--verification", default="")
    ap.add_argument("--upstream-archive", help="for a repacked kind: the official archive of this triple")
    ap.add_argument("--fetch", help="for a repacked kind: download the pinned official archive into this folder")
    args = ap.parse_args()

    upstream = repack(args) if args.kind in fcbin.REPACKS else None
    kind = fcbin.spec_of(args.kind)
    stage = Path(args.stage)
    program = fcbin.program_name(args.kind, args.triple)
    if not (stage / program).is_file():
        sys.exit(f"{program} is not in {stage}")
    documents = {}
    for name in kind["documents"]:
        if not (stage / name).is_file():
            sys.exit(f"notice file {name} is not in {stage}")
        documents[name] = fcbin.sha256_file(stage / name)

    library_dir = args.library_dir
    if library_dir is None:
        found = [p.name for p in sorted(stage.iterdir()) if p.is_dir()]
        if len(found) != 1:
            sys.exit(f"expected one library folder beside the program, found {found}")
        library_dir = found[0]

    path = Path(args.record)
    record = fcbin.load(path) if path.is_file() else {}
    if record.get("release") != args.release:
        record.pop("targets", None)
        record.pop("web", None)
    record.update(
        {
            "schema": 2,
            "program": kind["program"],
            "release": args.release,
            "licence": kind["licence"],
            "documents": documents,
        }
    )
    source = record.get("source") or {}
    source["upstream"] = upstream or source.get("upstream") or UPSTREAM[args.kind]
    source["asset"] = kind["source_asset"].format(release=args.release)
    if args.lock:
        source["lock"] = {"path": Path(args.lock).name, "sha256": fcbin.sha256_file(args.lock)}
    record["source"] = source

    targets = record.get("targets") or {}
    entries = fcbin.file_entries(stage, program)
    needed = fcbin.system_libraries(stage, args.triple)
    targets[args.triple] = {
        "protocol": kind["protocol"],
        "archive": kind["asset"].format(release=args.release, triple=args.triple),
        "folder": kind["folder"].format(release=args.release, triple=args.triple),
        "programs": [program],
        "library_dir": library_dir,
        "libraries_found_by": kind.get("libraries_found_by", "PyInstaller bootloader: the library folder beside the program"),
        "minimum_os": args.minimum_os,
        "toolchain": args.toolchain,
        "verification": args.verification,
        "system_libraries_needed": needed,
        "files": entries,
    }
    record["targets"] = dict(sorted(targets.items()))
    record["licence_gates"] = GATES[args.kind] if args.kind in GATES else kind["gates"]
    fcbin.dump(path, record)
    print(f"recorded {len(entries)} files for {args.triple} in {path}")


if __name__ == "__main__":
    main()
