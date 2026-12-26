"""Words on the pages of a report in any script: Helvetica where it has the letters, otherwise a font of this computer, embedded as real text."""

import io
import unicodedata

from app.output.pdfwrite import num, subset_tag, write_font

PLAIN = {" ": 278, "!": 278, '"': 355, "#": 556, "$": 556, "%": 889, "&": 667, "'": 191, "(": 333, ")": 333, "*": 389, "+": 584, ",": 278, "-": 333, ".": 278, "/": 278, ":": 278, ";": 278, "<": 584, "=": 584, ">": 584, "?": 556, "@": 1015,
         "[": 278, "\\": 278, "]": 278, "^": 469, "_": 556, "`": 333, "{": 334, "|": 260, "}": 334, "~": 584, "\u00b7": 278, "\u2022": 350, "\u2013": 556, "\u20ac": 556, "\u2026": 1000, "\u2018": 222, "\u2019": 222, "\u201c": 333, "\u201d": 333, "\u00b0": 400, "\u00df": 611,
         **dict.fromkeys("0123456789abdeghnopquL", 556), **dict.fromkeys("ckJsvxyz", 500), "J": 500, "f": 278, "i": 222, "j": 222, "l": 222, "m": 833, "r": 333, "t": 278, "w": 722, **dict.fromkeys("ABEKPSVXY", 667), **dict.fromkeys("CDHNRUwU", 722),
         "F": 611, "G": 778, "I": 278, "M": 833, "O": 778, "Q": 778, "T": 611, "W": 944, "Z": 611, "&": 667}
HEAVY = {" ": 278, "!": 333, "'": 238, ",": 278, "-": 333, ".": 278, "/": 278, ":": 333, ";": 333, "?": 611, "(": 333, ")": 333, "\u00b7": 278, "#": 556, "%": 889, "+": 584, "_": 556,
         **dict.fromkeys("0123456789aceksvxyJ", 556), **dict.fromkeys("bdghnopquFLTZ", 611), **dict.fromkeys("EPSVXY", 667), **dict.fromkeys("ABCDHKNRU", 722), "G": 778, "O": 778, "Q": 778, "I": 278, "M": 833, "W": 944, "f": 333, "i": 278, "j": 278, "l": 278, "m": 889, "r": 389, "t": 333, "w": 778, "z": 500}


BOOK = ("DejaVuSans", "arial", "NotoSans-Regular", "NotoSansCJK-Regular", "NotoSansCJKjp-Regular", "NotoSansCJKsc-Regular", "YuGothR", "msgothic", "meiryo", "msyh", "simsun", "malgun", "PingFang", "Hiragino Sans GB", "AppleSDGothicNeo")


def plain(s: str) -> bool:
    try:
        s.encode("cp1252")
        return True
    except UnicodeEncodeError:
        return False


class CffFace:
    """A font with cubic outlines, which the plot writer leaves out, put into the PDF with only the letters that are used."""

    def __init__(self, src) -> None:
        self.src, self.gids, self.chars = src, set(), {}
        cff = src.ttf["CFF "].cff
        self.keyed = hasattr(cff[cff.fontNames[0]], "ROS")
        self.order = src.ttf.getGlyphOrder()

    def code(self, gid: int) -> int:
        return int(self.order[gid][3:]) if self.keyed and self.order[gid].startswith("cid") else gid

    def write(self, pdf, tag: str) -> int:
        from fontTools import subset
        from fontTools.ttLib import TTFont

        path = self.src.path
        ttf = TTFont(path, fontNumber=self.src.index if path.lower().endswith((".ttc", ".otc")) else -1, lazy=True)
        opts = subset.Options()
        opts.retain_gids = not self.keyed
        opts.notdef_outline, opts.hinting, opts.layout_features = True, False, []
        opts.drop_tables += ["GSUB", "GPOS", "GDEF", "BASE", "VORG", "vhea", "vmtx", "DSIG", "kern"]
        cut = subset.Subsetter(opts)
        cut.populate(gids=sorted(self.gids | {0}))
        cut.subset(ttf)
        out = io.BytesIO()
        ttf.save(out)
        out.seek(0)
        data = TTFont(out).getTableData("CFF ")
        k = 1000.0 / self.src.upem
        base = "%s+%s" % (tag, "".join(c for c in self.src.family() if c.isalnum() and c.isascii()) or "Font")
        ff = pdf.stream("/Subtype /CIDFontType0C", data)
        head = self.src.ttf["head"]
        fd = pdf.add("<< /Type /FontDescriptor /FontName /%s /Flags 4 /FontBBox [%s] /ItalicAngle 0 /Ascent 880 /Descent -120 /CapHeight %s /StemV 80 /FontFile3 %d 0 R >>" % (base, " ".join(num(getattr(head, a) * k) for a in ("xMin", "yMin", "xMax", "yMax")), num(self.src.cap * k), ff))
        ws = " ".join("%d [%s]" % (self.code(g), num(self.src.hmtx[self.order[g]][0] * k)) for g in sorted(self.gids))
        cid = pdf.add("<< /Type /Font /Subtype /CIDFontType0 /BaseFont /%s /CIDSystemInfo << /Registry (Adobe) /Ordering (Identity) /Supplement 0 >> /FontDescriptor %d 0 R /DW 1000 /W [%s] >>" % (base, fd, ws))
        rows = ["<%04X> <%s>" % (c, u.encode("utf-16-be").hex().upper()) for c, u in sorted(self.chars.items())]
        cmap = ["/CIDInit /ProcSet findresource begin", "12 dict begin", "begincmap", "/CMapName /Adobe-Identity-UCS def", "/CMapType 2 def", "1 begincodespacerange", "<0000> <FFFF>", "endcodespacerange"]
        for i in range(0, len(rows), 100):
            cmap += ["%d beginbfchar" % len(rows[i:i + 100]), *rows[i:i + 100], "endbfchar"]
        cmap += ["endcmap", "CMapName currentdict /CMap defineresource pop", "end", "end"]
        tu = pdf.stream("", "\n".join(cmap).encode("ascii"))
        return pdf.add("<< /Type /Font /Subtype /Type0 /BaseFont /%s /Encoding /Identity-H /DescendantFonts [%d 0 R] /ToUnicode %d 0 R >>" % (base, cid, tu))


class Lettering:
    def __init__(self, pdf) -> None:
        self.pdf, self.faces, self.known = pdf, {}, {}

    def _face(self, ch: str):
        """The font of this computer that has the letter, and the number of its glyph."""
        if ch not in self.known:
            from app.output.fontembed import EmbedFont, embeddable
            from app.text import fonts

            chain = self.known.setdefault("", fonts.FontSet(_None()))
            book = (fonts.registry.by_stem(n) for n in BOOK) if ord(ch) > 0x2E7F or ord(ch) < 0x590 else ()
            src, out = next((f for f in book if f is not None and f.has(ch)), None) or chain.face_for(ch), None
            if src is not None and not src.is_stroke:
                key = (src.path, src.index)
                if key not in self.faces:
                    try:
                        face = EmbedFont(src) if embeddable(src.ttf) else CffFace(src) if "CFF " in src.ttf and _free(src.ttf) else None
                    except Exception:
                        face = None
                    self.faces[key] = (face, "U%d" % len(self.faces))
                face, name = self.faces[key]
                if face is not None:
                    glyph = src.cmap[ord(ch)]
                    out = (face, name, src.ttf.getGlyphID(glyph), src.hmtx[glyph][0] / src.upem)
            self.known[ch] = out
        return self.known[ch]

    def _runs(self, s: str) -> list:
        """The letters in the order in which they stand on the line, cut where the font changes."""
        order, shown = range(len(s)), list(s)
        if any(unicodedata.bidirectional(c) in ("R", "AL", "AN") for c in s):
            from app.text import arabic, bidi

            levels, base = bidi.resolve(s)
            order = bidi.reorder(s, levels, base)
            shown = arabic.presentation(s)
            shown = [bidi.mirror(c) if c and levels[i] % 2 else c for i, c in enumerate(shown)]
        out: list = []
        for i in order:
            c = shown[i]
            if not c or unicodedata.category(c) in ("Cf", "Cc"):
                continue
            face = None if plain(c) else self._face(c)
            if out and out[-1][0] is (face[0] if face else None):
                out[-1][1].append((c, face))
            else:
                out.append((face[0] if face else None, [(c, face)]))
        return out

    def width(self, s: str, size: float, bold: bool = False) -> float:
        w = HEAVY if bold else PLAIN
        if plain(s):
            return sum(w.get(c, 556) for c in s) * size / 1000.0
        return sum((face[3] * 1000.0 if face else w.get(c, 556)) for _f, run in self._runs(s) for c, face in run) * size / 1000.0

    def show(self, s: str, x: float, y: float, size: float, bold: bool = False, ink: str = "0 g") -> str:
        out = []
        for face, run in [(None, [(c, None) for c in s])] if plain(s) else self._runs(s):
            if face is None:
                t = "".join(c for c, _f in run).encode("cp1252", "replace").decode("latin-1").replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)").replace("\r", " ").replace("\n", " ")
                out.append("BT /%s %s Tf %s %s %s Td (%s) Tj ET" % ("F2" if bold else "F1", num(size), ink, num(x), num(y), t))
                x += self.width("".join(c for c, _f in run if plain(c)), size, bold)
                continue
            codes = []
            for c, (_face, name, gid, w) in run:
                face.gids.add(gid)
                code = gid
                if isinstance(face, CffFace):
                    code = face.code(gid)
                    face.chars[code] = c
                codes.append("%04X" % code)
                last = name
            out.append("BT /%s %s Tf %s %s %s Td <%s> Tj ET" % (last, num(size), ink, num(x), num(y), "".join(codes)))
            x += sum(f[3] for _c, f in run) * size
        return "\n".join(out)

    def wrap(self, s: str, size: float, width: float, bold: bool = False) -> list:
        out = []
        for para in str(s).replace("\r", "").replace("\t", "    ").split("\n"):
            line, used = "", 0.0
            for word in _words(para):
                w = self.width(word, size, bold)
                if line and used + self.width(word.rstrip(), size, bold) > width:
                    out.append(line.rstrip())
                    line, used = "", 0.0
                    word = word.lstrip()
                    w = self.width(word, size, bold)
                while w > width and len(word) > 1:
                    n = max(1, int(len(word) * width / w))
                    while n > 1 and self.width(word[:n], size, bold) > width:
                        n -= 1
                    out.append(word[:n])
                    word = word[n:]
                    w = self.width(word, size, bold)
                line, used = line + word, used + w
            out.append(line.rstrip())
        return out

    def write(self) -> str:
        """The fonts that were used, for the resources of the pages."""
        taken: set = set()
        out = []
        for key, (face, name) in self.faces.items():
            if face is not None and face.gids:
                tag = subset_tag(repr((key, sorted(face.gids))).encode("utf-8", "replace"), taken)
                out.append(" /%s %d 0 R" % (name, face.write(self.pdf, tag) if isinstance(face, CffFace) else write_font(self.pdf, face, tag)))
        return "".join(out)


class _None:
    is_stroke = False

    def has(self, _ch) -> bool:
        return False


def _free(ttf) -> bool:
    fs = int(getattr(ttf["OS/2"], "fsType", 0) or 0) if "OS/2" in ttf else 0
    return not fs & 0x0302


def _words(s: str) -> list:
    """The pieces between which a line may end: after a blank, and between the signs of East Asian writing."""
    out, cur = [], ""
    for c in s:
        wide = unicodedata.east_asian_width(c) in ("W", "F")
        if cur and (cur[-1] == " " and c != " " or wide and c not in "\u3002\u3001\uff0c\uff0e\uff01\uff1f\u300d\u300f\uff09" or not wide and unicodedata.east_asian_width(cur[-1]) in ("W", "F") and c != " "):
            out.append(cur)
            cur = ""
        cur += c
    if cur:
        out.append(cur)
    return out
