"""Removes the links PyInstaller puts beside the Python libraries for files that lie in a package's own folder. The deb, rpm
and AppImage bundlers turn every link into a full copy, so each such file was shipped twice. A link stays when a library that
needs it could not find the file without it: neither on its own search path nor in its package, which loads the shared files first."""
import os
import struct
import sys


def dynamic(path):
    """The names an ELF file needs and the folders it searches, or None for any other file."""
    with open(path, "rb") as handle:
        data = handle.read()
    if data[:6] != b"\x7fELF\x02\x01":
        return None
    phoff = struct.unpack_from("<Q", data, 0x20)[0]
    size, count = struct.unpack_from("<HH", data, 0x36)
    segments = [struct.unpack_from("<IIQQQQQQ", data, phoff + i * size) for i in range(count)]
    entry = next((s for s in segments if s[0] == 2), None)
    if entry is None:
        return [], []
    rows = []
    for at in range(entry[2], entry[2] + entry[5], 16):
        tag, value = struct.unpack_from("<qQ", data, at)
        if tag == 0:
            break
        rows.append((tag, value))
    table = dict(rows).get(5)
    base = next((s[2] + table - s[3] for s in segments if s[0] == 1 and table is not None and s[3] <= table < s[3] + s[5]), None)
    if base is None:
        return [], []

    def text(value):
        return data[base + value:data.index(b"\0", base + value)].decode("utf-8", "replace")

    search = [part for tag, value in rows if tag in (15, 29) for part in text(value).split(":") if part]
    return [text(value) for tag, value in rows if tag == 1], search


def needless_links(folder):
    links, users = {}, []
    for base, _dirs, files in os.walk(folder):
        for name in sorted(files):
            path = os.path.join(base, name)
            if os.path.islink(path):
                target = os.path.realpath(path)
                if base == folder and os.path.isfile(target) and os.path.basename(target) == name and target.startswith(os.path.realpath(folder) + os.sep):
                    links[name] = path
                continue
            try:
                found = dynamic(path)
            except (struct.error, ValueError):
                found = None
            if found:
                users.append((base, *found))
    kept = set()
    for base, needed, search in users:
        for name in needed:
            if name not in links or name in kept:
                continue
            places = [os.path.normpath(part.replace("${ORIGIN}", base).replace("$ORIGIN", base)) for part in search]
            above = base
            while len(above) > len(folder):
                places.append(above)
                above = os.path.dirname(above)
            if not any(os.path.isfile(os.path.join(place, name)) for place in places if os.path.realpath(place) != os.path.realpath(folder)):
                kept.add(name)
    return {name: path for name, path in links.items() if name not in kept}, kept


def main():
    if len(sys.argv) != 2 or not os.path.isdir(sys.argv[1]):
        sys.exit("usage: single_files.py <library folder of a frozen program>")
    gone, kept = needless_links(sys.argv[1])
    saved = sum(os.path.getsize(path) for path in gone.values())
    for path in gone.values():
        os.remove(path)
    print(f"[formCAD] {len(gone)} links to files in package folders removed, {saved / 1e6:.0f} MB less in each Linux package; {len(kept)} kept because a library needs them")


if __name__ == "__main__":
    main()
