import argparse
import fnmatch
import gzip
import hashlib
import io
import json
import os
import re
import shutil
import struct
import subprocess
import tarfile
import textwrap
import zipfile
from pathlib import Path

KINDS = {
    "kernel": {
        "program": "formcad-kernel",
        "tag": "occt",
        "asset": "occt-lgpl-{release}-{triple}.tar.gz",
        "folder": "occt-lgpl-{release}-{triple}",
        "record": "occt-licence.json",
        "readme": "README-occt.md",
        "source_asset": "occt-source-{release}.tar.gz",
        "licence": "LGPL-2.1-only WITH OCCT-exception-1.0",
        "documents": ["LGPL-2.1.txt", "OCCT-EXCEPTION.txt", "KERNEL-LIBRARIES-LICENCES.txt", "THIRD-PARTY-NOTICES.txt"],
        "libraries": "libraries-kernel.json",
        "protocol": 2,
    },
    "mesher": {
        "program": "formcad-mesher",
        "tag": "mesher",
        "asset": "mesher-lgpl-{release}-{triple}.tar.gz",
        "folder": "mesher-lgpl-{release}-{triple}",
        "record": "mesher-licence.json",
        "readme": "README-mesher.md",
        "source_asset": "mesher-source-{release}.tar.gz",
        "licence": "LGPL-2.1-only",
        "documents": ["LGPL-2.1.txt", "OCCT-EXCEPTION.txt", "NETGEN-LICENSE.txt", "MESHER-LIBRARIES-LICENCES.txt", "THIRD-PARTY-NOTICES.txt"],
        "libraries": "libraries-mesher.json",
        "protocol": 1,
    },
    "bim": {
        "program": "formcad-bim",
        "tag": "bim",
        "asset": "bim-gpl-{release}-{triple}.tar.gz",
        "folder": "bim-gpl-{release}-{triple}",
        "record": "bim-licence.json",
        "readme": "README-bim.md",
        "source_asset": "bim-source-{release}.tar.gz",
        "licence": "GPL-3.0-or-later",
        "documents": ["GPL-3.0.txt", "LGPL-3.0.txt", "LGPL-2.1.txt", "OCCT-EXCEPTION.txt", "BIM-LIBRARIES-LICENCES.txt", "THIRD-PARTY-NOTICES.txt"],
        "offer": "GPL-OFFER.txt",
        "libraries": "libraries-bim.json",
        "web": {
            "asset": "bim-web-{release}.tar.gz",
            "folder": "bim-web-{release}",
            "parts": "web-bim.json",
            "documents": ["LGPL-3.0.txt", "GPL-3.0.txt", "LGPL-2.1.txt", "OCCT-EXCEPTION.txt", "BIM-LIBRARIES-LICENCES.txt"],
        },
        "protocol": 1,
    },
    "dwg": {
        "program": "formcad-dwg-tools",
        "executable": "dwg2dxf",
        "tag": "dwg",
        "asset": "dwg-gpl-{release}-{triple}.tar.gz",
        "folder": "dwg-gpl-{release}-{triple}",
        "record": "dwg-licence.json",
        "readme": "README-dwg.md",
        "source_asset": "dwg-source-{release}.tar.gz",
        "licence": "GPL-3.0-or-later",
        "documents": ["GPL-3.0.txt", "THIRD-PARTY-NOTICES.txt"],
        "offer": "GPL-OFFER.txt",
        "protocol": 0,
    },
}

EP_RELEASE = "https://github.com/NatLabRockies/EnergyPlus/releases/download/v26.2.0/"
EP_LICENCE = "BSD-3-Clause AND LicenseRef-EnergyPlus-name-clause"

REPACKS = {
    "energyplus": {
        "program": "energyplus",
        "title": "EnergyPlus version",
        "tag": "energyplus",
        "asset": "energyplus-{release}-{triple}.tar.gz",
        "folder": "energyplus-{release}-{triple}",
        "record": "energyplus-licence.json",
        "home": "energyplus",
        "readme": "README-energyplus.md",
        "source_asset": "energyplus-source-{release}.tar.gz",
        "licence": EP_LICENCE,
        "documents": ["EnergyPlus-LICENSE.txt", "THIRD-PARTY-NOTICES.txt"],
        "offer": None,
        "protocol": 0,
        "keep": [
            "energyplus", "energyplus-*", "energyplus.exe", "libenergyplusapi*", "energyplusapi.dll",
            "libpython3*", "python3*.dll", "libintl.*.dylib", "*.dll",
            "Energy+.idd", "Energy+.schema.epJSON", "ExpandObjects", "ExpandObjects.exe",
            "PostProcess/ReadVarsESO", "PostProcess/ReadVarsESO.exe",
            "LICENSE.txt", "PythonLicense.txt", "WeatherData/*",
        ],
        "extra_licences": {"apple": ["LGPL-2.1.txt"]},
        "libraries_found_by": "the program's own folder: RUNPATH $ORIGIN on Linux, @executable_path and @loader_path on macOS, the program folder on Windows",
        "minimum_os": {
            "aarch64-apple-darwin": "macOS 14.0",
            "x86_64-apple-darwin": "macOS 13.3",
            "x86_64-unknown-linux-gnu": "Ubuntu 24.04 (glibc 2.39) with libX11",
            "x86_64-pc-windows-msvc": "Windows 10 or later, x64",
        },
        "upstream": [
            {"name": "EnergyPlus official release archive", "version": "26.2.0", "licence": EP_LICENCE, "role": "binary",
             "triple": "aarch64-apple-darwin", "top": "EnergyPlus-26.2.0-4bd7a1f26f-Darwin-macOS14.0-arm64",
             "url": EP_RELEASE + "EnergyPlus-26.2.0-4bd7a1f26f-Darwin-macOS14.0-arm64.tar.gz",
             "bytes": 211999243, "sha256": "e32766aa8e81c56ee3771d6eb25b31ffde1512c4b191749c3f4de5a38a4ba560"},
            {"name": "EnergyPlus official release archive", "version": "26.2.0", "licence": EP_LICENCE, "role": "binary",
             "triple": "x86_64-apple-darwin", "top": "EnergyPlus-26.2.0-4bd7a1f26f-Darwin-macOS13.3-x86_64",
             "url": EP_RELEASE + "EnergyPlus-26.2.0-4bd7a1f26f-Darwin-macOS13.3-x86_64.tar.gz",
             "bytes": 218530271, "sha256": "4746bb63f8419c3666fb1e390e2a387a0300474113694ebcd14b3c9745d3b68f"},
            {"name": "EnergyPlus official release archive", "version": "26.2.0", "licence": EP_LICENCE, "role": "binary",
             "triple": "x86_64-unknown-linux-gnu", "top": "EnergyPlus-26.2.0-4bd7a1f26f-Linux-Ubuntu24.04-x86_64",
             "url": EP_RELEASE + "EnergyPlus-26.2.0-4bd7a1f26f-Linux-Ubuntu24.04-x86_64.tar.gz",
             "bytes": 242428036, "sha256": "b848da8236482a2171a67d7eab00c82162105b653ffab3ae3b6c2217c433a8a1"},
            {"name": "EnergyPlus official release archive", "version": "26.2.0", "licence": EP_LICENCE, "role": "binary",
             "triple": "x86_64-pc-windows-msvc", "top": "EnergyPlus-26.2.0-4bd7a1f26f-Windows-x86_64",
             "url": EP_RELEASE + "EnergyPlus-26.2.0-4bd7a1f26f-Windows-x86_64.zip",
             "bytes": 254821638, "sha256": "15ab698803f459444ec3e97ee52ab9f99db93a583819c7821b17dfcd7b4461e7"},
            {"name": "GNU gettext (libintl.8.dylib of the macOS archives)", "version": "1.0", "licence": "LGPL-2.1-or-later", "role": "source",
             "url": "https://ftp.gnu.org/gnu/gettext/gettext-1.0.tar.gz",
             "bytes": 32694085, "sha256": "85d99b79c981a404874c02e0342176cf75c7698e2b51fe41031cf6526d974f1a"},
        ],
        "gates": {
            "forbidden_names": ["libx264*", "libavcodec*", "libgpl*"],
            "needs_review": ["libintl*", "libssl*", "libcrypto*", "libgfortran*", "libquadmath*"],
            "note": "unmodified files of the official EnergyPlus release archives, run as a separate program; libintl (macOS) is LGPL-2.1-or-later and its source is the source asset of the release",
        },
    },
}

TRIPLES = (
    "aarch64-apple-darwin",
    "x86_64-apple-darwin",
    "x86_64-unknown-linux-gnu",
    "x86_64-pc-windows-msvc",
)

SOURCE_FILES = (".tar.gz", ".tar.xz", ".src.rpm", ".zip")

EPOCH = int(os.environ.get("SOURCE_DATE_EPOCH", "315532800"))


def release_arg(value):
    if not re.fullmatch(r"[0-9A-Za-z][0-9A-Za-z.\-]{0,40}", value):
        raise argparse.ArgumentTypeError("a release number holds letters, digits, dots and hyphens")
    return value


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def spec_of(kind):
    return KINDS[kind] if kind in KINDS else REPACKS[kind]


def all_kinds():
    return list(KINDS) + list(REPACKS)


def program_name(kind, triple):
    spec = spec_of(kind)
    return spec.get("executable", spec["program"]) + (".exe" if "windows" in triple else "")


def offer_name(kind):
    return spec_of(kind).get("offer", "LGPL-OFFER.txt")


def app_record_name(kind):
    return "kernel-licence.json" if kind == "kernel" else spec_of(kind)["record"]


def kept(rel, patterns):
    depth = rel.count("/")
    return any(p.count("/") == depth and fnmatch.fnmatchcase(rel, p) for p in patterns)


def upstream_for(record, kind, triple):
    items = (record.get("source") or {}).get("upstream") or REPACKS[kind]["upstream"]
    for item in items:
        if item.get("role") == "binary" and item.get("triple") == triple:
            return item
    return None


def copy_upstream(archive, top, patterns, stage):
    stage = Path(stage)
    count = 0
    if str(archive).endswith(".zip"):
        with zipfile.ZipFile(archive) as bundle:
            for info in bundle.infolist():
                rel = info.filename[len(top) + 1:] if info.filename.startswith(top + "/") else None
                if not rel or info.is_dir() or not kept(rel, patterns):
                    continue
                target = stage / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                with bundle.open(info) as src, open(target, "wb") as out:
                    shutil.copyfileobj(src, out)
                target.chmod(0o755 if rel.endswith(".exe") else 0o644)
                count += 1
        return count
    with tarfile.open(archive) as bundle:
        for member in bundle.getmembers():
            rel = member.name[len(top) + 1:] if member.name.startswith(top + "/") else None
            if not rel or member.isdir() or not kept(rel, patterns) or Path(rel).name.startswith("._"):
                continue
            target = stage / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            if member.issym():
                if member.linkname.startswith("/") or ".." in Path(member.linkname).parts or "/" in member.linkname:
                    raise ValueError(f"{rel} links outside its folder")
                os.symlink(member.linkname, target)
            elif member.isfile():
                with bundle.extractfile(member) as src, open(target, "wb") as out:
                    shutil.copyfileobj(src, out)
                target.chmod(0o755 if member.mode & 0o100 else 0o644)
            else:
                continue
            count += 1
    return count


def walk_files(root):
    out = []
    for folder, dirs, files in os.walk(root):
        dirs.sort()
        for name in sorted(files):
            full = Path(folder) / name
            out.append(full.relative_to(root).as_posix())
    return sorted(out)


def file_entries(root, program):
    entries = []
    for rel in walk_files(root):
        full = Path(root) / rel
        entry = {"path": rel, "sha256": sha256_file(full), "bytes": full.stat().st_size}
        if full.is_symlink():
            entry["link"] = os.readlink(full)
        entries.append(entry)
    entries.sort(key=lambda e: (e["path"] != program, e["path"]))
    return entries


def elf_needed(path):
    try:
        with open(path, "rb") as handle:
            data = handle.read()
    except OSError:
        return None
    if data[:6] != b"\x7fELF\x02\x01":
        return None
    try:
        by_sections = _needed_by_sections(data)
        return _needed_by_segments(data) if by_sections is None else by_sections
    except (struct.error, ValueError, IndexError, StopIteration):
        return None


def _needed_by_sections(data):
    shoff = struct.unpack_from("<Q", data, 0x28)[0]
    shentsize, shnum = struct.unpack_from("<HH", data, 0x3A)
    sections = [struct.unpack_from("<IIQQQQIIQQ", data, shoff + i * shentsize) for i in range(shnum)]
    for _name, kind, _flags, _addr, offset, size, link, _info, _align, _entsize in sections:
        if kind == 6:
            names = []
            for pos in range(offset, offset + size, 16):
                tag, value = struct.unpack_from("<qQ", data, pos)
                if tag == 0:
                    break
                if tag == 1:
                    start = sections[link][4] + value
                    names.append(data[start:data.index(b"\0", start)].decode("utf-8", "replace"))
            return names
    return None


def _needed_by_segments(data):
    phoff = struct.unpack_from("<Q", data, 0x20)[0]
    phentsize, phnum = struct.unpack_from("<HH", data, 0x36)
    segments = [struct.unpack_from("<IIQQQQQQ", data, phoff + i * phentsize) for i in range(phnum)]
    dynamic = next(((offset, size) for kind, _flags, offset, _addr, _paddr, size, _mem, _align in segments if kind == 2), None)
    if dynamic is None:
        return []
    names, table = [], None
    for pos in range(dynamic[0], dynamic[0] + dynamic[1], 16):
        tag, value = struct.unpack_from("<qQ", data, pos)
        if tag == 0:
            break
        if tag == 1:
            names.append(value)
        elif tag == 5:
            table = value
    if not names:
        return []
    strings = next(offset + table - addr for kind, _flags, offset, addr, _paddr, size, _mem, _align in segments if kind == 1 and table is not None and addr <= table < addr + size)
    return [data[strings + name:data.index(b"\0", strings + name)].decode("utf-8", "replace") for name in names]


def macho_needed(path):
    try:
        out = subprocess.run(["otool", "-L", str(path)], capture_output=True, text=True, timeout=30).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    names = []
    for line in out.splitlines()[1:]:
        match = re.match(r"\s+(\S+)", line)
        if match:
            names.append(match.group(1))
    return names


def system_libraries(root, triple):
    present = {Path(rel).name for rel in walk_files(root)}
    wanted = set()
    for rel in walk_files(root):
        full = Path(root) / rel
        if full.is_symlink():
            continue
        if "linux" in triple:
            names = elf_needed(full)
        elif "apple" in triple:
            names = macho_needed(full) if full.suffix in ("", ".so", ".dylib") else None
        else:
            names = None
        for name in names or []:
            base = Path(name).name
            if base not in present and not name.startswith("@"):
                wanted.add(base if "linux" in triple else name)
    return sorted(wanted)


def reproducible_tar(source_dir, folder, target):
    source_dir = Path(source_dir)
    raw = io.BytesIO()
    with tarfile.open(fileobj=raw, mode="w", format=tarfile.GNU_FORMAT) as tar:
        names = [folder] + [folder + "/" + rel for rel in all_paths(source_dir)]
        for arc in names:
            real = source_dir if arc == folder else source_dir / arc[len(folder) + 1:]
            info = tarfile.TarInfo(arc)
            info.mtime = EPOCH
            info.uid = info.gid = 0
            info.uname = info.gname = ""
            if real.is_symlink():
                info.type = tarfile.SYMTYPE
                info.linkname = os.readlink(real)
                info.mode = 0o777
                tar.addfile(info)
            elif real.is_dir():
                info.type = tarfile.DIRTYPE
                info.mode = 0o755
                tar.addfile(info)
            else:
                info.size = real.stat().st_size
                info.mode = 0o755 if os.access(real, os.X_OK) else 0o644
                with open(real, "rb") as handle:
                    tar.addfile(info, handle)
    with open(target, "wb") as out:
        with gzip.GzipFile(filename="", mode="wb", fileobj=out, mtime=0, compresslevel=6) as gz:
            gz.write(raw.getvalue())


def all_paths(root):
    out = []
    for folder, dirs, files in os.walk(root):
        dirs.sort()
        base = Path(folder).relative_to(root)
        for name in sorted(dirs) + sorted(files):
            out.append((base / name).as_posix())
    return sorted(out)


LIBRARY = re.compile(r"\.(so|dylib|dll|pyd|a|lib)(\.[0-9.]+)?$", re.IGNORECASE)


def is_library(rel):
    return bool(LIBRARY.search(rel)) or rel.rsplit("/", 1)[-1] == "Python"


def part_of(rel, parts):
    low = rel.lower()
    for part in parts:
        for pattern in part["files"]:
            pattern = pattern.lower()
            tries = (pattern, "*/" + pattern) if "/" in pattern else (pattern,)
            subject = low if "/" in pattern else low.rsplit("/", 1)[-1]
            if any(fnmatch.fnmatchcase(subject, p) for p in tries):
                return part
    return None


def parts_table(table):
    lines = []
    for part in table["parts"]:
        lines += [f"  {part['name']}, {part['version']}", f"    licence: {part['licence']}", f"    source: {part['source']}", f"    files: {', '.join(part['files'])}"]
    for text in table.get("compiled_in") or []:
        lines += ["", *textwrap.wrap(text, 95, initial_indent="  ", subsequent_indent="  ", break_long_words=False)]
    return "\n".join(lines)


def list_libraries(stage, table, release, triple):
    found, unknown = {}, []
    for rel in walk_files(stage):
        if not is_library(rel):
            continue
        part = part_of(rel, table["parts"])
        if part is None:
            unknown.append(rel)
        else:
            found.setdefault(part["name"], (part, []))[1].append(rel)
    lines = [f"Shared libraries of this archive: release {release}, {triple}", "",
             "Every compiled library file, with the work it belongs to, its licence and its source.",
             "Licence texts are beside this file and in the *.dist-info folders of the library folder."]
    for part, files in (found[p["name"]] for p in table["parts"] if p["name"] in found):
        lines += ["", f"{part['name']}, {part['version']}", f"  licence: {part['licence']}", f"  source: {part['source']}", *(f"  {rel}" for rel in files)]
    if unknown:
        lines += ["", "Not matched to a work yet", *(f"  {rel}" for rel in unknown)]
    (Path(stage) / "SHARED-LIBRARIES.txt").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    return unknown


def write_notices(kind, stage, release, triple, here):
    spec = spec_of(kind)
    stage, here = Path(stage), Path(here)
    values = {"release": release, "triple": triple, "version": release.split("-")[0]}
    templates = here / spec.get("home", "templates")
    unknown = []
    if spec.get("libraries"):
        table = load(templates / spec["libraries"])
        values["libraries"] = parts_table(table)
        unknown = list_libraries(stage, table, release, triple)
    for name in spec["documents"]:
        if name == "THIRD-PARTY-NOTICES.txt":
            template = (templates / f"THIRD-PARTY-NOTICES-{kind}.txt").read_text(encoding="utf-8")
            (stage / name).write_text(template.format(**values), encoding="utf-8", newline="\n")
        else:
            shutil.copyfile(here / "licences" / name, stage / name)
    for family, names in (spec.get("extra_licences") or {}).items():
        if family in triple:
            for name in names:
                shutil.copyfile(here / "licences" / name, stage / name)
    readme = (templates / spec["readme"]).read_text(encoding="utf-8")
    (stage / "README.md").write_text(readme.format(**values), encoding="utf-8", newline="\n")
    offer = offer_name(kind)
    if offer:
        shutil.copyfile(here / offer, stage / offer)
    return unknown


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def dump(path, data):
    Path(path).write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def forbidden_files(target, patterns):
    names = [e["path"] for e in target.get("files", [])] + list(target.get("system_libraries_needed") or [])
    return [n for n in names if any(fnmatch.fnmatchcase(n.rsplit("/", 1)[-1].lower(), p.lower()) for p in patterns)]


def extract_checked(archive, destination):
    if destination.exists():
        shutil.rmtree(destination)
    destination.mkdir(parents=True)
    with tarfile.open(archive) as bundle:
        bundle.extractall(destination, filter="data")


def verify_folder(folder, expected):
    present = {}
    for rel in walk_files(folder):
        present[rel] = Path(folder) / rel
    problems = []
    for entry in expected:
        rel = entry["path"]
        if rel not in present:
            problems.append(f"{rel} is missing")
        elif sha256_file(present[rel]) != entry["sha256"]:
            problems.append(f"{rel} does not match its recorded sha256")
        elif present[rel].stat().st_size != entry["bytes"]:
            problems.append(f"{rel} has a different size than recorded")
    listed = {e["path"] for e in expected}
    for rel in present:
        if rel not in listed:
            problems.append(f"{rel} is not in the record")
    return problems
