#!/usr/bin/env python3
import argparse
import shutil
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fcbin

GCC_28 = {
    "name": "GCC with libquadmath, libgfortran and libgomp (Linux, AlmaLinux source package)",
    "version": "8.5.0-28.el8_10.alma.1",
    "licence": "GPL-3.0-or-later WITH GCC-exception-3.1, LGPL-2.1-or-later for libquadmath",
    "url": "https://vault.almalinux.org/8.10/BaseOS/Source/Packages/gcc-8.5.0-28.el8_10.alma.1.src.rpm",
    "sha256": "c94dbbd2cd6d5d01a5a6822ea18f8ce34942c25a80e17b4682d547d5e652dbd0",
}
FREEIMAGE = "LicenseRef-FreeImage-Public-License-1.0"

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
        {
            "name": "LibRaw (Linux, AlmaLinux source package)",
            "version": "0.19.5-6.el8_10",
            "licence": "LGPL-2.1-only OR CDDL-1.0",
            "url": "https://vault.almalinux.org/8.10/AppStream/Source/Packages/LibRaw-0.19.5-6.el8_10.src.rpm",
            "sha256": "31b9a716f8d401ba9e36a992444d7ad20b5ac72f67e8d125ee03c9e5462826ac",
        },
        {
            "name": "LibRaw (macOS, Windows)",
            "version": "0.22.2",
            "licence": "LGPL-2.1-only OR CDDL-1.0",
            "url": "https://www.libraw.org/data/LibRaw-0.22.2.tar.gz",
            "sha256": "de86b035655accff8d4010f1a221fdf50d353cb7b1422ba26f14a0db92612cfa",
        },
        {
            "name": "FreeImage (Linux, EPEL source package)",
            "version": "3.17.0-5.el8",
            "licence": FREEIMAGE,
            "url": "https://kojipkgs.fedoraproject.org/packages/freeimage/3.17.0/5.el8/src/freeimage-3.17.0-5.el8.src.rpm",
            "sha256": "35f85bfb74bde3c1faaf93a8b585c625c0e29b5e95df68a800a1984c8cebe3ac",
        },
        {
            "name": "FreeImage (macOS; the Windows file does not say its version)",
            "version": "3.18.0",
            "licence": FREEIMAGE,
            "url": "https://downloads.sourceforge.net/project/freeimage/Source%20Distribution/3.18.0/FreeImage3180.zip",
            "sha256": "f41379682f9ada94ea7b34fe86bf9ee00935a3147be41b6569c9605a53e438fd",
        },
        GCC_28,
        {
            "name": "GCC with libgomp of the OpenCascade wheel (Linux, AlmaLinux source package)",
            "version": "8.5.0-29.el8_10.alma.1",
            "licence": "GPL-3.0-or-later WITH GCC-exception-3.1",
            "url": "https://vault.almalinux.org/8.10/BaseOS/Source/Packages/gcc-8.5.0-29.el8_10.alma.1.src.rpm",
            "sha256": "66aa234be56b435ee99420540cff9ee41d89a555e541f6b3e523962e361450fc",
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
        GCC_28,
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
            "name": "GMP (Linux and macOS)",
            "version": "6.3.0",
            "licence": "LGPL-3.0-or-later OR GPL-2.0-or-later",
            "url": "https://ftp.gnu.org/gnu/gmp/gmp-6.3.0.tar.xz",
            "sha256": None,
        },
        {
            "name": "MPFR (Linux and macOS)",
            "version": "3.1.6",
            "licence": "LGPL-3.0-or-later",
            "url": "https://ftp.gnu.org/gnu/mpfr/mpfr-3.1.6.tar.xz",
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
        GCC_28,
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

READLINE = ["libreadline*", "libhistory*", "readline*.so", "libgdbm*", "_gdbm*.so"]

GATES = {
    "kernel": {
        "forbidden_names": ["libx264*", "libx265*", "libavcodec*", "libgpl*", *READLINE],
        "needs_review": ["libfreeimage*", "libraw*", "libjasper*", "libquadmath*", "libgfortran*", "libgomp*"],
        "note": "review entries are bundled by the OpenCascade wheel or by numpy, scipy and scikit-learn wheels; each needs its licence text and source location in THIRD-PARTY-NOTICES.txt before a release is published; FreeImage is used under the FreeImage Public License 1.0, the owner's choice of 2026-12-24",
    },
    "mesher": {
        "forbidden_names": ["libx264*", "libgpl*", *READLINE],
        "needs_review": ["libGLU*", "libXmu*", "libXt*", "ng_mpich*", "ng_openmpi*", "libnggui*", "libtogl*"],
        "note": "Netgen's wheel carries its GUI and MPI pieces; the mesher never uses them and the freeze script excludes the GUI modules",
    },
    "bim": {
        "forbidden_names": ["libx264*", "libx265*", "libavcodec*", "ifcopenshell_geometry_kernel_cgal*.dll", "ifcopenshell_geometry_svgfill*.dll", *READLINE],
        "needs_review": [],
        "note": "the whole archive is GPL-3.0-or-later (bcf-client, and on Linux and macOS the plugins with CGAL compiled in); it is a separate program the app downloads on request and never links; SHARED-LIBRARIES.txt in each archive names the work, licence and source of every library file; the Windows archive leaves the CGAL plugins out, because they hold MPIR and MPFR in versions the wheel does not name",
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
        if record.get("release") and args.kind in UPSTREAM:
            pins = {i["url"]: i.get("sha256") for i in record["source"]["upstream"]}
            record["source"]["upstream"] = [{**i, "sha256": i["sha256"] or pins.get(i["url"])} for i in UPSTREAM[args.kind]]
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
    forbidden = fcbin.forbidden_files(targets[args.triple], record["licence_gates"]["forbidden_names"])
    if forbidden:
        sys.exit(f"{args.triple}: this build holds or needs libraries that must not be in it: {', '.join(forbidden)}. Nothing was recorded.")
    fcbin.dump(path, record)
    print(f"recorded {len(entries)} files for {args.triple} in {path}")


if __name__ == "__main__":
    main()
