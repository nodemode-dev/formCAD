import math
import os
import re

import numpy as np

FACTOR = {"s": "scale", "x": "x", "y": "y"}
NUMBERS = {130: "TRACK1", 131: "ZIG", 132: "BOX", 133: "CIRC1", 134: "BAT"}
SHAPE_FILE = "ltypeshp.shx"


def symbol(**kw) -> dict:
    out = {"length": 0.0, "style": "Standard", "scale": 1.0, "rotation": 0.0, "absolute": False, "x": 0.0, "y": 0.0}
    out.update(kw)
    return out


def is_symbol(el) -> bool:
    return "text" in el or "shape" in el


def parse_body(body: str) -> list:
    out = []
    for part in re.findall(r"\[(?:\"[^\"]*\"|[^\]\"])*\]|[^,\[\]]+", body):
        part = part.strip()
        if not part:
            continue
        if not part.startswith("["):
            try:
                out.append({"length": float(part)})
            except ValueError:
                continue
            continue
        inner = part[1:-1].strip()
        m = re.match(r'"([^"]*)"\s*,?', inner)
        fields = [f.strip() for f in inner[m.end():].split(",")] if m else [f.strip() for f in inner.split(",")]
        el = symbol()
        if m:
            el["text"] = m.group(1)
            el["style"] = fields.pop(0) if fields and "=" not in fields[0] and fields[0] else "Standard"
        else:
            if not fields or not fields[0]:
                continue
            el["shape"] = fields.pop(0)
            el["style"] = fields.pop(0) if fields and "=" not in fields[0] else ""
        for f in fields:
            k, _, v = f.partition("=")
            k = k.strip().lower()
            deg = 1.0
            v = v.strip().lower()
            for tail, unit in (("d", 1.0), ("r", 180.0 / math.pi), ("g", 0.9)):
                if v.endswith(tail):
                    v, deg = v[:-1], unit
                    break
            try:
                n = float(v)
            except ValueError:
                continue
            if k in FACTOR:
                el[FACTOR[k]] = n
            elif k in ("r", "a", "u"):
                el["rotation"] = n * deg
                el["absolute"] = k == "a"
                if k == "u":
                    el["upright"] = True
        out.append(el)
    return out


def total(els) -> float:
    return float(sum(abs(float(e.get("length", 0.0) or 0.0)) for e in els if not is_symbol(e)))


def _shape_style(doc, name):
    font = name if str(name).lower().endswith(".shx") else SHAPE_FILE
    st = doc.styles.find_shx(font)
    return st if st is not None else doc.styles.add_shx(font)


def to_tags(rec: dict, doc):
    from ezdxf.entities.ltype import LinetypePattern
    from ezdxf.lldxf.extendedtags import Tags
    from ezdxf.lldxf.types import dxftag

    els = rec.get("elements", [])
    if not any(is_symbol(e) for e in els):
        return None
    rows = []
    for e in els:
        if not is_symbol(e):
            rows.append([float(e.get("length", 0.0) or 0.0), None])
        elif rows and rows[-1][1] is None:
            rows[-1][1] = e
        else:
            rows.append([-1e-9, e])
    tags = Tags([dxftag(72, 65), dxftag(73, len(rows)), dxftag(40, total(els))])
    for length, e in rows:
        tags.append(dxftag(49, length))
        if e is None:
            tags.append(dxftag(74, 0))
            continue
        text = "text" in e
        number = 0 if text else shape_number(e)
        style = (doc.styles.get(e["style"]) if e.get("style") in doc.styles else doc.styles.get("Standard")) if text else _shape_style(doc, e.get("style") or "")
        if style.dxf.handle is None:
            tags.append(dxftag(74, 0))
            continue
        tags.append(dxftag(74, (1 if e.get("absolute") else 0) | (2 if text else 4)))
        tags.append(dxftag(75, number))
        tags.append(dxftag(340, style.dxf.handle))
        tags.append(dxftag(46, float(e.get("scale", 1.0))))
        tags.append(dxftag(50, float(e.get("rotation", 0.0))))
        tags.append(dxftag(44, float(e.get("x", 0.0))))
        tags.append(dxftag(45, float(e.get("y", 0.0))))
        if text:
            tags.append(dxftag(9, str(e["text"])))
    return LinetypePattern(tags)


def shape_number(e) -> int:
    if e.get("number"):
        return int(e["number"])
    name = str(e.get("shape", "")).upper()
    m = re.fullmatch(r"(?:SHAPE|#)?(\d+)", name)
    return int(m.group(1)) if m else next((n for n, s in NUMBERS.items() if s == name), 0)


def from_tags(tags, doc) -> list:
    out = []
    cur = None
    for t in tags:
        if t.code == 49:
            if not 0 < abs(float(t.value)) < 1e-8:
                out.append({"length": float(t.value)})
            cur = None
        elif t.code == 74 and int(t.value) & 6:
            cur = symbol(absolute=bool(int(t.value) & 1), rotation=0.0)
            cur["text" if int(t.value) & 2 else "shape"] = ""
            out.append(cur)
        elif cur is None:
            continue
        elif t.code == 75 and "shape" in cur:
            cur["number"] = int(t.value)
            cur["shape"] = NUMBERS.get(int(t.value), "SHAPE%d" % int(t.value))
        elif t.code == 340:
            st = doc.entitydb.get(str(t.value))
            if st is not None and st.dxftype() == "STYLE":
                cur["style"] = str(st.dxf.get("font", "") or "") if "shape" in cur else str(st.dxf.name or "Standard")
            elif "shape" in cur:
                cur["style"] = ""
        elif t.code == 9 and "text" in cur:
            cur["text"] = str(t.value)
        elif t.code in (46, 50, 44, 45):
            cur[{46: "scale", 50: "rotation", 44: "x", 45: "y"}[t.code]] = float(t.value)
    return out


def dwg_tags(rec: dict, doc, wide: bool, ref):
    from ezdxf.entities.ltype import LinetypePattern
    from ezdxf.lldxf.extendedtags import Tags
    from ezdxf.lldxf.types import dxftag

    dashes = rec.get("dashes") or []
    if not any(int(d.get("shape_flag", 0)) & 6 for d in dashes):
        return None
    area = bytes(rec.get("text_area") or b"")
    tags = Tags([dxftag(72, 65), dxftag(73, len(dashes)), dxftag(40, float(sum(abs(d["length"]) for d in dashes)))])
    for d in dashes:
        flag = int(d.get("shape_flag", 0))
        tags.append(dxftag(49, float(d["length"])))
        st = doc.entitydb.get(ref(d.get("shapefile")) or "") if flag & 6 else None
        if st is None:
            tags.append(dxftag(74, 0))
            continue
        tags.append(dxftag(74, flag & 7))
        tags.append(dxftag(75, 0 if flag & 2 else int(d.get("shape_code", 0))))
        tags.append(dxftag(340, st.dxf.handle))
        tags.append(dxftag(46, float(d.get("scale", 1.0))))
        tags.append(dxftag(50, math.degrees(float(d.get("rotation", 0.0)))))
        tags.append(dxftag(44, float(d.get("x_offset", 0.0))))
        tags.append(dxftag(45, float(d.get("y_offset", 0.0))))
        if flag & 2:
            at = int(d.get("shape_code", 0))
            if wide:
                raw = area[at:]
                end = next((i for i in range(0, len(raw) - 1, 2) if raw[i:i + 2] == b"\0\0"), len(raw))
                text = raw[:end].decode("utf-16-le", "replace")
            else:
                text = area[at:].split(b"\0", 1)[0].decode("cp1252", "replace")
            tags.append(dxftag(9, text))
    return LinetypePattern(tags)


def _circle(cx, cy, r, a0=0.0, a1=360.0):
    t = np.radians(np.linspace(a0, a1, max(5, int(abs(a1 - a0) / 15) + 1)))
    return np.column_stack([cx + r * np.cos(t), cy + r * np.sin(t)])


BUILT_IN = {
    "ZIG": [np.array([[0.0, 0.0], [1.0, 1.0], [2.0, -1.0], [3.0, 0.0]])],
    "BOX": [np.array([[0.0, 1.0], [0.0, -1.0], [2.0, -1.0], [2.0, 1.0], [0.0, 1.0]])],
    "CIRC1": [_circle(1.0, 0.0, 1.0, 180.0, 540.0)],
    "TRACK1": [np.array([[0.0, -1.0], [0.0, 1.0]])],
    "BAT": [_circle(0.0, 1.0, 1.0, 0.0, -180.0), np.array([[1.0, 1.0], [1.0, -1.0]]), _circle(2.0, -1.0, 1.0, 180.0, 0.0), np.array([[3.0, -1.0], [3.0, 1.0]])],
}
_files: dict = {}


def shape_strokes(el, folder: str) -> list:
    font = str(el.get("style") or "")
    path = find_file(font, folder) if font.lower().endswith((".shx", ".shp")) else ""
    if path:
        key = (path, os.stat(path).st_mtime_ns)
        if key not in _files:
            try:
                from ezdxf.fonts import shapefile

                _files[key] = shapefile.readfile(path)
            except Exception:
                _files[key] = None
        sf = _files[key]
        number = shape_number(el)
        if sf is not None and number in sf.shapes:
            try:
                return [np.array([[p.x, p.y] for p in sub.flattening(0.02)]) for sub in sf.render_shape(number).to_path2d().sub_paths()]
            except Exception:
                return []
    return BUILT_IN.get(str(el.get("shape", "")).upper(), [])


def find_file(font: str, folder: str) -> str:
    from app.core import reach

    if os.path.isabs(font) and not reach.refusal(font) and os.path.isfile(font):
        return font
    leaf = font.replace("\\", "/").rsplit("/", 1)[-1].lower()
    if folder and os.path.isdir(folder):
        for name in os.listdir(folder):
            if name.lower() == leaf and not reach.linked(os.path.join(folder, name), folder):
                return os.path.join(folder, name)
    return ""


def dress(doc, recs: dict, names: dict, ref, wide: bool) -> None:
    for h, name in names.items():
        if name not in doc.linetypes or h not in recs:
            continue
        pat = dwg_tags(recs[h], doc, wide, ref)
        if pat is not None:
            doc.linetypes.get(name).pattern_tags = pat
