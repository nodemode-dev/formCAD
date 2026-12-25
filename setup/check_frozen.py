import mmap
import os
import re
import sys

GPL_LIBRARIES = {
    "GNU Readline": r"readline|history",
    "GNU dbm": r"gdbm|gdbm_compat",
    "Berkeley DB 6 or later": r"db(?:_\w+)?-?(?:6|18)",
    "GNU Scientific Library": r"gsl|gslcblas",
    "GNU Linear Programming Kit": r"glpk",
    "GNU Binutils": r"bfd|opcodes",
    "FFTW": r"fftw3[flq]?(?:_threads|_omp|_mpi)?",
    "Poppler": r"poppler(?:-\w+)?",
    "x264": r"x264",
    "x265": r"x265",
    "Xvid": r"xvidcore",
    "libpostproc": r"postproc",
    "Rubber Band": r"rubberband",
    "vid.stab": r"vidstab",
}
LIBRARY = r"(?:%s)(?:[-._]?\d[\w.+-]*|-[0-9a-f]{8}[\w.+-]*)?\.(?:so(?:\.[\d.]+)?|dylib|dll)"
NAMES = [(work, re.compile("lib" + LIBRARY % names + "|" + r"(?:%s)[-.\d]*\.dll" % names, re.I)) for work, names in GPL_LIBRARIES.items()]
NAMES.append(("GNU Readline", re.compile(r"readline(?:\.[\w-]+)*\.(?:so|dylib|pyd)", re.I)))
NAMES.append(("GNU dbm", re.compile(r"_gdbm(?:\.[\w-]+)*\.(?:so|dylib|pyd)", re.I)))
# Paths that only GNU Readline holds, so a copy linked into another file is found too. libedit reads .editrc.
READLINE_TEXTS = (b"~/.inputrc", b"/etc/inputrc")
PROGRAM_STARTS = (b"\x7fELF", b"MZ", b"\xcf\xfa\xed\xfe", b"\xce\xfa\xed\xfe", b"\xca\xfe\xba\xbe", b"\xca\xfe\xba\xbf")


def holds_readline(path):
    with open(path, "rb") as handle:
        if not handle.read(4).startswith(PROGRAM_STARTS):
            return False
        with mmap.mmap(handle.fileno(), 0, access=mmap.ACCESS_READ) as data:
            return all(data.find(text) >= 0 for text in READLINE_TEXTS)


def forbidden(folder):
    found = []
    for base, _dirs, files in os.walk(folder):
        for name in sorted(files):
            path = os.path.join(base, name)
            work = next((work for work, pattern in NAMES if pattern.fullmatch(name)), None)
            if work is None and os.path.isfile(path) and holds_readline(path):
                work = "GNU Readline, linked into this file"
            if work:
                found.append((os.path.relpath(path, folder), work))
    return sorted(found)


def warn_without_notice(folder):
    sys.dont_write_bytecode = True
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import notices_system
    missing = notices_system.without_notice(folder)
    if missing:
        print("[formCAD] warning: THIRD-PARTY-NOTICES.txt names no licence for these libraries in the engine; add them to setup/notices_system.py:\n"
              + "\n".join(f"  {path}" for path in missing), file=sys.stderr)


def main():
    if len(sys.argv) not in (2, 3) or sys.argv[2:] not in ([], ["--engine"]):
        sys.exit("usage: check_frozen.py <frozen folder> [--engine]")
    folder = sys.argv[1]
    if not os.path.isdir(folder):
        sys.exit(f"[formCAD] error: the frozen folder is missing: {folder}")
    found = forbidden(folder)
    if found:
        rows = "\n".join(f"  {path} ({work})" for path, work in found)
        sys.exit(f"[formCAD] error: the frozen folder {folder} holds GPL libraries that FormCAD must not ship:\n{rows}\n"
                 "Leave out the Python module that needs them with --exclude-module in the freeze script, then freeze again.")
    if sys.argv[2:]:
        warn_without_notice(folder)
    print(f"[formCAD] no GPL library that must stay out was found in {folder}")


if __name__ == "__main__":
    main()
