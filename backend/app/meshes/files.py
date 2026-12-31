import json
import os
import re

import numpy as np

from app.core import textfile
from app.interchange.errors import InterchangeError, Report
from app.meshes import dress, formats, store
from app.meshes.core import Mesh, MeshError, weld
from app.param.units import LENGTH_MM, mm_per_unit
from app.render import looks
from app.solid import scene, work
from app.solid.work import SolidError

MESH_EXT = (".stl", ".obj")
WELD_EXACT = 1e-7


def unit_mm(d, unit: str = "") -> float:
    if unit:
        key = unit.lower()
        if key not in LENGTH_MM:
            raise InterchangeError('Unknown unit "%s". Use one of %s.' % (unit, ", ".join(sorted(LENGTH_MM))), "badunit")
        return LENGTH_MM[key]
    return mm_per_unit(d)


def read_file(path: str, scale_mm: float) -> tuple:
    ext = os.path.splitext(path)[1].lower()
    try:
        with open(path, "rb") as fh:
            data = fh.read(formats.MAX_FILE + 1)
    except OSError as err:
        raise InterchangeError("Cannot open the file: %s" % err, "io")
    try:
        m, info = formats.read_stl(data) if ext == ".stl" else formats.read_obj(data)
    except MeshError as err:
        raise InterchangeError(str(err), "badmesh")
    except ValueError as err:
        raise InterchangeError("The file holds a number that cannot be read.", "badmesh") from err
    return Mesh(m.v * scale_mm, m.t), info


def mtl_row(name: str, says: dict) -> dict:
    kd = says.get("Kd") or [0.8, 0.8, 0.8]
    see = says.get("d", 1.0 - says["Tr"] if "Tr" in says else 1.0)
    shine = says.get("Ns")
    row = {"name": dress.looks.clean_name(name).lstrip("@ ").strip() or "Material", "base_color": dress.hex_of(kd), "opacity": min(1.0, max(0.0, see)), "metallic": min(1.0, max(0.0, says.get("Pm", 0.0))),
           "roughness": min(1.0, max(0.0, says["Pr"] if "Pr" in says else (2.0 / (max(0.0, shine) + 2.0)) ** 0.25 if shine is not None else 0.6)), "clearcoat": min(1.0, max(0.0, says.get("Pc", 0.0)))}
    if max(says.get("Ke") or [0.0]) > 0.0:
        row["emissive"], row["emissive_intensity"] = dress.hex_of(says["Ke"]), 1.0
    return row


def obj_looks(m: Mesh, wear: dict | None, folder: str, report: Report) -> tuple:
    """Materials of the MTL file beside an OBJ file, as runs of triangles in a new order."""
    if not wear:
        return m, [], None
    said: dict = {}
    for name in wear["libs"]:
        data = dress.beside(folder, name)
        if data is None:
            report.warn("The material file %s is not beside the OBJ file; its colours and pictures are missing." % os.path.basename(name.replace("\\", "/")))
        else:
            said.update(formats.read_mtl(textfile.decode(data)))
    order, runs = dress.sorted_runs(wear["of"])
    out = []
    uv, whole = wear["uv"][order], wear["whole"][order]
    for key, first, count in runs:
        name = wear["names"][key] if key >= 0 else ""
        says = said.get(name)
        if says is None:
            continue
        row = {"material": mtl_row(name, says), "first": first, "count": count, "picture": None, "uv": None}
        if says.get("map") and whole[first:first + count].all():
            row["picture"] = dress.beside(folder, says["map"])
            row["uv"], row["name"] = uv[first:first + count], os.path.basename(says["map"].replace("\\", "/"))
            if row["picture"] is None:
                report.warn("The picture %s is not beside the OBJ file." % row["name"])
            elif "Kd" not in says:
                row["material"]["base_color"] = "#ffffff"
        out.append(row)
    plain = len(out) == 1 and out[0]["count"] == len(m.t)
    return Mesh(m.v, m.t[order]), out, dress.rgb_of(out[0]["material"]) if plain else None


def mesh_drawing(path: str, report: Report, unit: str = "", target=None):
    from app.doc.model import Drawing

    d = Drawing(True if target is None else target.metric)
    if target is not None:
        d.header["INSUNITS"] = target.header.get("INSUNITS", 4)
    else:
        d.header["INSUNITS"] = 4
    scale = unit_mm(d, unit)
    m, info = read_file(path, scale)
    stem = os.path.splitext(os.path.basename(path))[0]
    m, worn, rgb = obj_looks(m, info.get("wear"), os.path.dirname(path), report)
    body = store.new_body(d, m, stem, {"op": "import", "format": os.path.splitext(path)[1][1:].lower(), "form": info.get("form")}, mm_per_unit(d), rgb=rgb)
    if worn:
        dress.bring(d, body, worn, report)
    d.add_entity(body, "model")
    s = body.summary
    report.note("%d triangles and %d vertices read (%s)." % (s["triangles"], s["vertices"], info.get("form")))
    if not unit:
        report.warn("The file carries no unit (%s is a unitless format); its numbers are read as %s." % (os.path.splitext(path)[1][1:].upper(), "millimetres" if scale == 1.0 else "drawing units"))
    from app.meshes import exchange

    diag_mm = float(((m.v.max(axis=0) - m.v.min(axis=0)) ** 2).sum() ** 0.5)
    exchange.plausibility(report, stem, diag_mm, "the chosen unit", diag_mm / scale, scale)
    if s["naked_edges"]:
        report.warn("The mesh has %d naked edges in %d loops." % (s["naked_edges"], s["naked_loops"]))
    if s["nonmanifold_edges"]:
        report.warn("The mesh has %d non-manifold edges." % s["nonmanifold_edges"])
    for n in info.get("notes") or []:
        report.note(n)
    report.count("meshes")
    return d


def solid_mesh(d, body, detail: float = 1.0) -> Mesh:
    raw = work.mesh_for(d, body, detail)
    p = scene.parse(raw)
    if not p["nv"] or not p["nt"]:
        raise MeshError("The solid has no triangles.")
    m = Mesh(p["pos"].astype(np.float64), p["idx"].astype(np.int64).reshape(-1, 3))
    diag = float(np.linalg.norm(m.v.max(axis=0) - m.v.min(axis=0)))
    out, _ = weld(m, max(WELD_EXACT, diag * 2e-6))
    off = np.array(body.offset, dtype=np.float64) * mm_per_unit(d)
    return Mesh(out.v + off, out.t)


def body_mesh(d, ent, detail: float = 1.0) -> Mesh:
    if ent.kind == "meshbody":
        m = store.load(d, ent)
        return Mesh(m.v + np.array(ent.offset, dtype=np.float64) * mm_per_unit(d), m.t)
    return solid_mesh(d, ent, detail)


def mtl_of(wear: list, stem: str) -> tuple:
    """Runs for the OBJ writer, and the files that go beside it: the MTL first, then the pictures."""
    if not any(w["groups"] or w["rgb"] for w in wear):
        return None, {}
    stem = re.sub(r"\s+", "_", stem)
    lines, pictures, known, runs = ["# FormCAD MTL"], {}, {}, []
    for w in wear:
        mine = []
        for g in dress.part_groups(w):
            row = g["material"] or dress.looks.full({"name": "Colour", "base_color": dress.hex_of(w["rgb"] or [0.78, 0.78, 0.8]), "roughness": 0.6})
            key = (json.dumps(row, sort_keys=True), g["pic"])
            if key not in known:
                base = re.sub(r"[^A-Za-z0-9_.-]+", "_", row["name"]).strip("_") or "Material"
                known[key] = base if base not in known.values() else "%s_%d" % (base, len(known) + 1)
                lines += ["", "newmtl %s" % known[key], "Kd %.4f %.4f %.4f" % tuple(dress.rgb_of(row)), "Ks 0.04 0.04 0.04", "Ns %.4g" % min(1000.0, max(0.0, 2.0 / max(row["roughness"], 0.05) ** 4 - 2.0)), "d %.4g" % min(row["opacity"], 1.0 - 0.7 * row["transmission"]),
                          "Pm %.4g" % row["metallic"], "Pr %.4g" % row["roughness"], "illum 2"]
                if row["emissive_intensity"] > 0.0:
                    lines.append("Ke %.4f %.4f %.4f" % tuple(dress.rgb_of({"base_color": row["emissive"]})))
                if g["pic"]:
                    name = "%s_%s" % (stem, g["pic"])
                    pictures[name] = g["picture"]
                    lines.append("map_Kd %s" % name)
            mine.append((known[key], g["tris"], g["uv"]))
        runs.append(mine)
    return runs, {"%s.mtl" % stem: ("\n".join(lines) + "\n").encode("utf-8"), **pictures}


def write_file(d, path: str, entities: list, binary: bool = True, unit: str = "", detail: float = 1.0) -> dict:
    ext = os.path.splitext(path)[1].lower()
    scale = unit_mm(d, unit)
    parts = []
    wear = []
    for e in entities:
        if e.kind == "meshbody" and e.points_only:
            continue
        if e.kind in ("meshbody", "solidbody"):
            groups = []
            try:
                worn = dress.solid(d, e, detail, 0.0, lambda d, e, x, _y: scene.parse(work.mesh_for(d, e, x))) if ext == ".obj" and e.kind == "solidbody" else None
                m, groups = worn if worn else (body_mesh(d, e, detail), [])
                if ext == ".obj" and e.kind == "meshbody":
                    groups = dress.mesh(d, e, m)
            except (SolidError, MeshError) as err:
                raise InterchangeError("%s: %s" % (e.name or "A body", err), "kernel")
            parts.append((e.name or "mesh", Mesh(m.v / scale, m.t)))
            wear.append({"mesh": m, "groups": groups, "rgb": list(e.rgb) if len(e.rgb or []) == 3 else None})
    if not parts:
        raise InterchangeError("There are no meshes or solids to write.", "empty")
    beside = {}
    try:
        if ext == ".stl":
            data = formats.write_stl(formats.merged([m for _n, m in parts]), binary, parts[0][0])
        else:
            stem = os.path.splitext(os.path.basename(path))[0]
            runs, beside = mtl_of(wear, stem)
            data = formats.write_obj(parts, runs, next(iter(beside), ""))
    except MeshError as err:
        raise InterchangeError(str(err), "badmesh")
    for name, raw in [*beside.items(), (os.path.basename(path), data)]:
        full = os.path.join(os.path.dirname(path), name)
        with open(full + ".part", "wb") as fh:
            fh.write(raw)
        os.replace(full + ".part", full)
    tri = sum(len(m.t) for _n, m in parts)
    return {"path": path, "objects": len(parts), "triangles": tri, "bytes": len(data), "form": "binary" if binary and ext == ".stl" else ("ascii" if ext == ".stl" else "obj"), "unit_mm": scale, "beside": list(beside), "lost": looks.loss(entities, "STL") if ext == ".stl" else ""}
