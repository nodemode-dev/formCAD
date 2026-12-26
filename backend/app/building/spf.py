"""The text form of an IFC file, read and changed line by line in the engine, for what a BIM worker does not write itself."""
import re

ROOTED = re.compile(r"^#(\d+)=(IFC[A-Z0-9]+)\('([0-3][0-9A-Za-z_$]{21})'", re.M)
REF = re.compile(r"#(\d+)")
LINE = re.compile(r"#(\d+)\s*=\s*(IFC[A-Z0-9]+)\s*\((.*)\)\s*;\s*\Z", re.S)


def text(v) -> str:
    out, wide = [], []

    def flush() -> None:
        if wide:
            out.append("\\X2\\%s\\X0\\" % "".join(wide))
            wide.clear()

    for c in str(v):
        n = ord(c)
        if 32 <= n < 127:
            flush()
            out.append({"'": "''", "\\": "\\\\"}.get(c, c))
        elif n > 0xFFFF:
            flush()
            out.append("\\X4\\%08X\\X0\\" % n)
        else:
            wide.append("%04X" % n)
    flush()
    return "'%s'" % "".join(out)


def plain(s: str) -> str:
    """The words of a quoted value; empty for $."""
    if not s.startswith("'"):
        return ""
    s = s[1:-1].replace("''", "'")
    s = re.sub(r"\\X4\\([0-9A-Fa-f]+)\\X0\\", lambda m: bytes.fromhex(m.group(1)).decode("utf-32-be", "replace"), s)
    s = re.sub(r"\\X2\\([0-9A-Fa-f]+)\\X0\\", lambda m: bytes.fromhex(m.group(1)).decode("utf-16-be", "replace"), s)
    s = re.sub(r"\\X\\([0-9A-Fa-f]{2})", lambda m: chr(int(m.group(1), 16)), s)
    s = re.sub(r"\\S\\(.)", lambda m: chr(ord(m.group(1)) + 128), s)
    return s.replace("\\\\", "\\")


def num(v) -> str:
    s = repr(round(float(v), 9) + 0.0)
    if "e" in s:
        m, e = s.split("e")
        return "%s%sE%d" % (m, "" if "." in m else ".", int(e))
    return s[:-1] if s.endswith(".0") else s


def split(body: str) -> list:
    """The values between the outer brackets of one entity."""
    out, depth, start, i, n = [], 0, 0, 0, len(body)
    while i < n:
        c = body[i]
        if c == "'":
            i = body.index("'", i + 1)
        elif c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
        elif c == "," and not depth:
            out.append(body[start:i].strip())
            start = i + 1
        i += 1
    out.append(body[start:].strip())
    return out


class Spf:
    """An IFC file as the worker writes it: one entity on one line."""

    def __init__(self, raw: str) -> None:
        self.head, _, rest = raw.partition("DATA;\n")
        body, _, self.tail = rest.rpartition("ENDSEC;")
        self.rows: dict = {}
        for line in body.split("\n"):
            if line.startswith("#"):
                self.rows[int(line[1:line.index("=")])] = line
        self.next = max(self.rows, default=0) + 1
        self.roots = {m.group(3): int(m.group(1)) for m in ROOTED.finditer(body)}

    def kind(self, i: int) -> str:
        line = self.rows[i]
        return line[line.index("=") + 1:line.index("(")].strip()

    def args(self, i: int) -> list:
        line = self.rows[i]
        return split(line[line.index("(") + 1:line.rindex(")")])

    def set(self, i: int, kind: str, args: list) -> None:
        self.rows[i] = "#%d=%s(%s);" % (i, kind, ",".join(args))

    def add(self, kind: str, *args) -> str:
        i = self.next
        self.next += 1
        self.set(i, kind, list(args))
        return "#%d" % i

    def every(self, *kinds) -> list:
        marks = tuple("=%s(" % k for k in kinds)
        return [i for i, line in self.rows.items() if line.startswith(marks, line.index("="))]

    def drop(self, starts: list) -> None:
        """Takes entities out with everything that nothing else needs, and a style with the body it paints."""
        users: dict = {}
        for i, line in self.rows.items():
            for r in REF.findall(self.args_text(line)):
                users.setdefault(int(r), set()).add(i)
        todo, first = list(starts), set(starts)
        while todo:
            i = todo.pop()
            if i not in self.rows:
                continue
            left = [u for u in users.get(i, ()) if u in self.rows]
            paint = [u for u in left if self.kind(u) == "IFCSTYLEDITEM" and self.args(u)[0] == "#%d" % i]
            if i not in first and len(paint) < len(left):
                continue
            for u in (i, *paint):
                todo += [int(r) for r in REF.findall(self.args_text(self.rows.pop(u))) if int(r) != i]

    @staticmethod
    def args_text(line: str) -> str:
        return line[line.index("("):]

    def write(self) -> str:
        return "%sDATA;\n%s\nENDSEC;%s" % (self.head, "\n".join(self.rows.values()), self.tail)


def scan(raw: str, kinds) -> dict:
    """Entities of some kinds out of any IFC text, however its lines are broken: {id: (kind, values)}."""
    want = re.compile(r"#(\d+)\s*=\s*(%s)\s*\(((?:[^';]|'(?:[^']|'')*')*)\)\s*;" % "|".join(kinds), re.I)
    return {int(m.group(1)): (m.group(2).upper(), split(m.group(3).replace("\r", "").replace("\n", ""))) for m in want.finditer(raw)}
