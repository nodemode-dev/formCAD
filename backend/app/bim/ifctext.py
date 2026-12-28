"""What the reader of the BIM worker passes over in the text of an IFC file: records written inside other records, and an end that is missing."""
import os
import re
import tempfile
import zipfile

INNER = re.compile(rb"[(,]\s*(IFC[A-Z0-9]+)\s*\(")
RECORD = re.compile(rb"#(\d+)\s*=\s*(IFC[A-Z0-9]+)")
ITSELF = re.compile(rb"^#(\d+)\s*=\s*(IFC[A-Z0-9]+)\((?=[^\n]*#\1[,)])[^\n]*;", re.M)
VALUES = {b"IFCLABEL", b"IFCTEXT", b"IFCIDENTIFIER", b"IFCBOOLEAN", b"IFCLOGICAL", b"IFCREAL", b"IFCINTEGER", b"IFCNUMERIC", b"IFCDATE", b"IFCDATETIME", b"IFCTIME", b"IFCDURATION", b"IFCTIMESTAMP", b"IFCURIREFERENCE", b"IFCBINARY",
          b"IFCPOSITIVEINTEGER", b"IFCDESCRIPTIVEMEASURE", b"IFCARCINDEX", b"IFCLINEINDEX", b"IFCFONTSTYLE", b"IFCFONTVARIANT", b"IFCFONTWEIGHT", b"IFCTEXTALIGNMENT", b"IFCTEXTDECORATION", b"IFCTEXTFONTNAME", b"IFCTEXTTRANSFORMATION", b"IFCNULLSTYLE"}


def read(path: str) -> bytes:
    if path.lower().endswith(".ifczip"):
        with zipfile.ZipFile(path) as z:
            name = next((n for n in z.namelist() if n.lower().endswith(".ifc")), None)
            return z.read(name) if name else b""
    with open(path, "rb") as fh:
        return fh.read()


def nested(path: str) -> dict:
    """The records of a file that hold other records in their own text, by number. The reader turns each inner one into a pointer to the record itself."""
    try:
        text = read(path)
    except (OSError, zipfile.BadZipFile):
        return {}
    out = {}
    for m in INNER.finditer(text):
        if m[1] in VALUES or m[1].endswith((b"MEASURE", b"ENUM", b"ENUMERATION")):
            continue
        start = text.rfind(b";", 0, m.start()) + 1
        end = text.find(b";", m.end())
        head = RECORD.search(text, start, m.start())
        if head and end > 0:
            out[int(head[1])] = (head[2], b" ".join(text[head.start():end + 1].split()))
    return out


def mend(path: str, kept: dict) -> int:
    """Writes the records of the first file back where a saved one points at itself. Gives how many."""
    if not kept:
        return 0
    text, done = read(path), 0

    def put(m):
        nonlocal done
        was = kept.get(int(m[1]))
        if was is None or was[0] != m[2]:
            return m[0]
        done += 1
        return was[1]

    new = ITSELF.sub(put, text)
    if not done:
        return 0
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(os.path.abspath(path)), suffix=".part")
    os.close(fd)
    try:
        if path.lower().endswith(".ifczip"):
            with zipfile.ZipFile(path) as z, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as out:
                first = next(n for n in z.namelist() if n.lower().endswith(".ifc"))
                for n in z.namelist():
                    out.writestr(n, new if n == first else z.read(n))
        else:
            with open(tmp, "wb") as fh:
                fh.write(new)
        os.chmod(tmp, os.stat(path).st_mode & 0o777)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    return done


def cut_off(path: str) -> str:
    """A word for a file that stops before its end; what stood after that is not in it."""
    if not path.lower().endswith(".ifc"):
        return ""
    try:
        with open(path, "rb") as fh:
            fh.seek(max(0, os.path.getsize(path) - 4096))
            tail = fh.read()
    except OSError:
        return ""
    return "" if b"ENDSEC" in tail[tail.rfind(b"#") + 1:] or b"END-ISO-10303" in tail else "The file stops before its end, so elements may be missing. Ask for a complete copy."
