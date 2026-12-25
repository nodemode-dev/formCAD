import fnmatch
import os
import re
from typing import List, Optional, Tuple

TEXTS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "licence_texts", "system")
MAY = "May be included in the engine, as a separate file or inside the Python runtime, depending on the system it was built on."
# name, version line, licence, source, note, file names in a frozen engine
LIBRARIES = (
    ("bzip2", "1", "bzip2-1.0.6", "https://sourceware.org/bzip2/", "Used by Python for bz2.", ("libbz2*",)),
    ("expat", "2", "MIT", "https://github.com/libexpat/libexpat", "Used by Python for XML.", ("libexpat*",)),
    ("gcc-runtime", "any", "GPL-3.0-or-later WITH GCC-exception-3.1; libquadmath is LGPL-2.1-or-later", "https://gcc.gnu.org/",
     "The files are libstdc++, libgcc_s, libgomp, libgfortran and libquadmath, unmodified. The GNU General Public License "
     "version 3, the GCC Runtime Library Exception and the notice of libquadmath are printed in the numpy section below.",
     ("libstdc++*", "libgcc_s*", "libgomp*", "libgfortran*", "libquadmath*")),
    ("libedit", "3", "BSD-3-Clause", "https://www.thrysoee.dk/editline/", "Some Python builds use it for line editing.", ("libedit*",)),
    ("libffi", "3", "MIT", "https://github.com/libffi/libffi", "Used by Python for ctypes.", ("libffi*",)),
    ("libuuid", "2", "BSD-3-Clause", "https://github.com/util-linux/util-linux",
     "Part of util-linux, used by Python for uuid. Copyright (C) 1996, 1997, 1998, 1999 Theodore Ts'o.", ("libuuid*",)),
    ("libuv", "1", "MIT AND BSD-2-Clause AND ISC", "https://github.com/libuv/libuv",
     "Compiled into uvloop, which the engine includes or not depending on the system: on macOS and Linux, not on Windows.", ("libuv.*",)),
    ("microsoft-runtime","14", "Microsoft Distributable Code terms", "https://github.com/python/cpython/blob/v3.12.13/PC/crtlicense.txt",
     "Windows only: the Visual C++ and Universal C runtime files that come with Python for Windows. The text is the one Python ships for them.",
     ("msvcp140*", "vcruntime140*", "concrt140*", "vcomp140*", "ucrtbase.dll", "api-ms-win-*")),
    ("mpdecimal", "any", "BSD-2-Clause", "https://www.bytereef.org/mpdecimal/", "Used by Python for decimal.", ("libmpdec*",)),
    ("ncurses", "6", "X11-distribute-modifications-variant", "https://invisible-island.net/ncurses/",
     "Used by Python for curses; libtinfo is part of it.", ("libncurses*", "libtinfo*", "libpanel*")),
    ("openssl", "3", "Apache-2.0", "https://www.openssl.org/",
     "Used by Python for ssl and hashlib; the cryptography package has its own OpenSSL compiled in, under the same licence. "
     "The Apache License 2.0 is printed under cryptography below.", ("libssl*", "libcrypto*", "libpyssl*", "libpycrypto*", "libpyerrors*")),
    ("sqlite", "3", "blessing (public domain)", "https://sqlite.org/", "Used by Python for sqlite3.", ("libsqlite3*", "sqlite3.dll")),
    ("xz", "5", "0BSD OR public domain", "https://tukaani.org/xz/",
     "Only its library liblzma, used by Python for lzma: public domain up to 5.4, 0BSD from 5.6.", ("liblzma*",)),
    ("zlib", "1", "Zlib", "https://zlib.net/", "Used by Python for zlib.", ("libz.*", "zlib1.dll")),
)
# Libraries that another section of the notices names already.
NAMED = {
    "python": ("libpython3*", "python3*.dll", "Python"),
    "numpy": ("libscipy_openblas*",),
    "mujoco": ("libmujoco*", "mujoco.dll", "libactuator.*", "libelasticity.*", "libsdf_plugin.*", "libsensor.*",
               "actuator.dll", "elasticity.dll", "sdf_plugin.dll", "sensor.dll"),
    "pypdfium2": ("libpdfium.*", "pdfium.dll"),
}
SHARED = re.compile(r"lib.+\.so(\.\d+)*|.+\.(dylib|dll)|Python", re.I)
EXTENSION = re.compile(r".+\.(cpython-\d+[\w-]*|abi3)\.so", re.I)


def texts(name: str) -> List[Tuple[str, str]]:
    folder = os.path.join(TEXTS, name)
    if not os.path.isdir(folder):
        return []
    found = []
    for base in sorted(os.listdir(folder)):
        with open(os.path.join(folder, base), encoding="utf-8") as handle:
            found.append((base, "\n".join(line.rstrip() for line in handle.read().split("\n"))))
    return found


def rows() -> List[Tuple[str, str, str, str, List[Tuple[str, str]], str]]:
    return [(name, version, licence, source, texts(name), note if note.startswith("Compiled into") else f"{MAY} {note}") for name, version, licence, source, note, _files in LIBRARIES]


def keys() -> set:
    return {(row[0], row[1]) for row in LIBRARIES}


def notice_of(filename: str) -> Optional[str]:
    named = [(row[0], row[5]) for row in LIBRARIES] + list(NAMED.items())
    return next((name for name, patterns in named if any(fnmatch.fnmatch(filename.lower(), p.lower()) for p in patterns)), None)


def without_notice(folder: str) -> List[str]:
    found = set()
    for base, _dirs, files in os.walk(folder):
        for name in files:
            if SHARED.fullmatch(name) and not EXTENSION.fullmatch(name) and notice_of(name) is None:
                found.add(os.path.relpath(os.path.join(base, name), folder))
    return sorted(found)
