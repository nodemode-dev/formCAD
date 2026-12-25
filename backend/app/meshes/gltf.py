import base64
import json
import math
import os
import struct
from urllib.parse import unquote

import numpy as np

from app.core import guard, reach
from app.meshes import dress
from app.meshes.core import Mesh, MeshError

MAX_JSON = 64 * 1024 * 1024
MAX_BUFFER = 512 * 1024 * 1024
MAX_NODES = 100000
MAX_DEPTH = 64
WINDOW_LIMITS = {"file": MAX_BUFFER, "json": MAX_JSON, "triangles": 5_000_000, "vertices": 5_000_000, "who": ""}
AGENT_LIMITS = {"file": 64 << 20, "json": 16 << 20, "triangles": 1_000_000, "vertices": 1_000_000, "who": " for a macro or agent"}


def limits():
    return AGENT_LIMITS if guard.CALLER.get() else WINDOW_LIMITS
COMPONENT = {5120: "i1", 5121: "u1", 5122: "i2", 5123: "u2", 5125: "u4", 5126: "f4"}
WIDTH = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT2": 4, "MAT3": 9, "MAT4": 16}
METAL_WORDS = ("steel", "iron", "aluminium", "aluminum", "brass", "bronze", "copper", "titanium", "zinc", "nickel", "magnesium", "metal", "alloy")


def srgb_to_linear(c):
    c = max(0.0, min(1.0, float(c)))
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def linear_to_srgb(c):
    c = max(0.0, min(1.0, float(c)))
    return c * 12.92 if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055


def pbr_for(rgb, material_name):
    name = (material_name or "").lower()
    metal = any(w in name for w in METAL_WORDS)
    base = rgb if rgb else ([0.72, 0.74, 0.77] if metal else [0.78, 0.78, 0.8])
    return {
        "name": material_name or "Default",
        "pbrMetallicRoughness": {"baseColorFactor": [srgb_to_linear(base[0]), srgb_to_linear(base[1]), srgb_to_linear(base[2]), 1.0], "metallicFactor": 1.0 if metal else 0.0, "roughnessFactor": 0.4 if metal else 0.8},
        "doubleSided": False,
    }


def pad(blob: bytes, fill: bytes) -> bytes:
    return blob + fill * ((4 - len(blob) % 4) % 4)


def pbr_of(row: dict) -> tuple:
    """A library material as a glTF material, and the extensions it takes."""
    pbr = {"baseColorFactor": [srgb_to_linear(c) for c in dress.rgb_of(row)] + [float(row["opacity"])], "metallicFactor": float(row["metallic"]), "roughnessFactor": float(row["roughness"])}
    out = {"name": row["name"], "pbrMetallicRoughness": pbr, "doubleSided": False}
    if row["opacity"] < 1.0:
        out["alphaMode"] = "BLEND"
    ext = {}
    if row["transmission"] > 0.0:
        ext["KHR_materials_transmission"] = {"transmissionFactor": float(row["transmission"])}
        ext["KHR_materials_ior"] = {"ior": float(row["ior"])}
    if row["clearcoat"] > 0.0:
        ext["KHR_materials_clearcoat"] = {"clearcoatFactor": float(row["clearcoat"]), "clearcoatRoughnessFactor": float(row["clearcoat_roughness"])}
    if row["emissive_intensity"] > 0.0:
        out["emissiveFactor"] = [srgb_to_linear(c) for c in dress.rgb_of({"base_color": row["emissive"]})]
        ext["KHR_materials_emissive_strength"] = {"emissiveStrength": float(row["emissive_intensity"])}
    if ext:
        out["extensions"] = ext
    return out, set(ext)


def write_glb(parts: list, title: str = "FormCAD") -> bytes:
    bin_chunks = []
    views, accessors, meshes, nodes, materials = [], [], [], [], []
    images, textures = [], []
    used: set = set()
    offset = 0
    mat_index: dict = {}
    tex_index: dict = {}

    def view(raw: bytes, target: int = 0) -> int:
        nonlocal offset
        views.append({"buffer": 0, "byteOffset": offset, "byteLength": len(raw), **({"target": target} if target else {})})
        bin_chunks.append(pad(raw, b"\x00"))
        offset += len(bin_chunks[-1])
        return len(views) - 1

    def points(pos) -> int:
        lo, hi = pos.min(axis=0), pos.max(axis=0)
        accessors.append({"bufferView": view(pos.tobytes(), 34962), "componentType": 5126, "count": int(len(pos)), "type": "VEC3", "min": [float(x) for x in lo], "max": [float(x) for x in hi]})
        return len(accessors) - 1

    def picture(g) -> int:
        if g["pic"] not in tex_index:
            kind = g["pic"].rpartition(".")[2]
            images.append({"bufferView": view(g["picture"]), "mimeType": {"png": "image/png", "jpg": "image/jpeg", "webp": "image/webp"}[kind]})
            tex = {"sampler": 0, "source": len(images) - 1}
            if kind == "webp":
                tex = {"sampler": 0, "extensions": {"EXT_texture_webp": {"source": len(images) - 1}}}
                used.add("EXT_texture_webp")
            textures.append(tex)
            tex_index[g["pic"]] = len(textures) - 1
        return tex_index[g["pic"]]

    def material(p, g) -> int:
        row = g["material"]
        key = (json.dumps(row, sort_keys=True), g["pic"]) if row else (tuple(p.get("rgb") or ()), p.get("material") or "")
        if key not in mat_index:
            made, ext = pbr_of(row) if row else (pbr_for(p.get("rgb"), p.get("material")), set())
            used.update(ext)
            if g["pic"]:
                made["pbrMetallicRoughness"]["baseColorTexture"] = {"index": picture(g)}
            mat_index[key] = len(materials)
            materials.append(made)
        return mat_index[key]

    for p in parts:
        m = p["mesh"]
        if not len(m.t):
            continue
        whole = points((m.v * 0.001).astype("<f4"))
        prims = []
        for g in dress.part_groups(p):
            if g["pic"]:
                at = points((m.v[m.t[g["tris"]]].reshape(-1, 3) * 0.001).astype("<f4"))
                uv = np.stack([g["uv"][..., 0], 1.0 - g["uv"][..., 1]], axis=-1).reshape(-1, 2).astype("<f4")
                accessors.append({"bufferView": view(uv.tobytes(), 34962), "componentType": 5126, "count": int(len(uv)), "type": "VEC2"})
                prims.append({"attributes": {"POSITION": at, "TEXCOORD_0": len(accessors) - 1}, "material": material(p, g), "mode": 4})
                continue
            idx = m.t[g["tris"]].astype("<u4")
            accessors.append({"bufferView": view(idx.tobytes(), 34963), "componentType": 5125, "count": int(idx.size), "type": "SCALAR"})
            prims.append({"attributes": {"POSITION": whole}, "indices": len(accessors) - 1, "material": material(p, g), "mode": 4})
        meshes.append({"name": str(p.get("name") or "Body")[:120], "primitives": prims})
        nodes.append({"name": str(p.get("name") or "Body")[:120], "mesh": len(meshes) - 1})
    if not meshes:
        raise MeshError("There are no triangles to write.")
    root = {"name": "FormCAD Z-up to Y-up", "rotation": [-math.sqrt(0.5), 0.0, 0.0, math.sqrt(0.5)], "children": list(range(len(nodes)))}
    doc = {
        "asset": {"version": "2.0", "generator": "FormCAD", "extras": {"title": title, "sourceUnit": "mm", "note": "Metres, Y up. The root node turns the FormCAD Z-up model."}},
        "scene": 0,
        "scenes": [{"nodes": [len(nodes)]}],
        "nodes": nodes + [root],
        "meshes": meshes,
        "materials": materials,
        "accessors": accessors,
        "bufferViews": views,
        "buffers": [{"byteLength": offset}],
    }
    if textures:
        doc.update(images=images, textures=textures, samplers=[{"magFilter": 9729, "minFilter": 9987, "wrapS": 10497, "wrapT": 10497}])
    if used:
        doc["extensionsUsed"] = sorted(used)
    if "EXT_texture_webp" in used:
        doc["extensionsRequired"] = ["EXT_texture_webp"]
    js = pad(json.dumps(doc, separators=(",", ":")).encode("utf-8"), b" ")
    bn = b"".join(bin_chunks)
    total = 12 + 8 + len(js) + 8 + len(bn)
    return struct.pack("<4sII", b"glTF", 2, total) + struct.pack("<II", len(js), 0x4E4F534A) + js + struct.pack("<II", len(bn), 0x004E4942) + bn


def split_glb(data: bytes):
    if len(data) < 20:
        raise MeshError("The GLB file is truncated.")
    magic, version, length = struct.unpack_from("<4sII", data, 0)
    if magic != b"glTF" or version != 2:
        raise MeshError("The file is not a glTF 2.0 binary.")
    if length > len(data):
        raise MeshError("The GLB length field is larger than the file.")
    pos, js, bn = 12, None, None
    while pos + 8 <= length:
        clen, ctype = struct.unpack_from("<II", data, pos)
        pos += 8
        chunk = data[pos:pos + clen]
        if len(chunk) != clen:
            raise MeshError("A GLB chunk is cut off.")
        if ctype == 0x4E4F534A and js is None:
            js = chunk
        elif ctype == 0x004E4942 and bn is None:
            bn = chunk
        pos += clen
    if js is None:
        raise MeshError("The GLB file has no JSON chunk.")
    return json.loads(js.decode("utf-8")), bn


def load_buffers(doc, glb_bin, base_dir):
    out = []
    for b in doc.get("buffers", []):
        uri = b.get("uri")
        if uri is None:
            if glb_bin is None:
                raise MeshError("A buffer has no data.")
            out.append(glb_bin)
        elif uri.startswith("data:"):
            try:
                out.append(base64.b64decode(uri.split(",", 1)[1], validate=False))
            except (ValueError, IndexError):
                raise MeshError("A buffer data URI is malformed.")
        else:
            if base_dir is None or "/" in uri.replace("\\", "/") or uri.startswith(".") or os.path.isabs(uri):
                raise MeshError("A buffer file must sit in the same folder as the glTF file; \"%s\" is refused." % uri)
            full = os.path.join(base_dir, uri)
            reach.need(full, MeshError)
            if not os.path.isfile(full) or os.path.getsize(full) > MAX_BUFFER:
                raise MeshError("The buffer file \"%s\" is missing or too large." % uri)
            with open(full, "rb") as fh:
                out.append(fh.read())
        if len(out[-1]) > limits()["file"]:
            raise MeshError("A buffer is larger than the %d MB limit%s." % (limits()["file"] >> 20, limits()["who"]))
        if sum(len(x) for x in out) > limits()["file"]:
            raise MeshError("The buffers together are larger than the %d MB limit%s." % (limits()["file"] >> 20, limits()["who"]))
    return out


def accessor_array(doc, buffers, index):
    acc = doc["accessors"][index]
    if "sparse" in acc:
        raise MeshError("A sparse accessor is not supported.")
    dt = COMPONENT.get(acc.get("componentType"))
    width = WIDTH.get(acc.get("type"))
    if dt is None or width is None:
        raise MeshError("An accessor has an unknown type.")
    count = int(acc.get("count", 0))
    lim = limits()
    if count < 0 or count > 3 * lim["triangles"]:
        raise MeshError("An accessor holds %d elements; the limit is %d%s." % (count, 3 * lim["triangles"], lim["who"]))
    if "bufferView" not in acc:
        raise MeshError("An accessor without a buffer view (all zeros) is not supported.")
    view = doc["bufferViews"][acc["bufferView"]]
    buf = buffers[view["buffer"]]
    view_start = int(view.get("byteOffset", 0))
    view_len = int(view.get("byteLength", 0))
    if view_start < 0 or view_len < 0 or view_start + view_len > len(buf):
        raise MeshError("A buffer view reaches past the end of its buffer.")
    start = view_start + int(acc.get("byteOffset", 0))
    item = np.dtype(dt).itemsize * width
    stride = int(view.get("byteStride", 0)) or item
    if stride < item or stride > 252:
        raise MeshError("A buffer view has a byte stride that does not fit its accessor.")
    need = start + stride * (count - 1) + item if count else start
    if start < view_start or need > view_start + view_len:
        raise MeshError("An accessor reads past the end of its buffer view.")
    if need > len(buf):
        raise MeshError("An accessor reads past the end of its buffer.")
    if stride == item:
        arr = np.frombuffer(buf, dtype="<" + dt, count=count * width, offset=start).reshape(count, width)
    else:
        raw = np.frombuffer(buf, dtype=np.uint8, count=stride * (count - 1) + item, offset=start)
        rows = np.lib.stride_tricks.as_strided(raw, shape=(count, item), strides=(stride, 1))
        arr = np.frombuffer(np.ascontiguousarray(rows).tobytes(), dtype="<" + dt).reshape(count, width)
    return arr


def node_matrix(node):
    if "matrix" in node:
        m = np.array(node["matrix"], dtype=np.float64).reshape(4, 4).T
        return m
    t = node.get("translation", [0, 0, 0])
    q = node.get("rotation", [0, 0, 0, 1])
    s = node.get("scale", [1, 1, 1])
    x, y, z, w = [float(c) for c in q]
    n = math.sqrt(x * x + y * y + z * z + w * w) or 1.0
    x, y, z, w = x / n, y / n, z / n, w / n
    r = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)], [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)], [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])
    m = np.eye(4)
    m[:3, :3] = r * np.array(s, dtype=np.float64)
    m[:3, 3] = t
    return m


def unit_number(v, default: float, hi: float = 1.0) -> float:
    try:
        return max(0.0, min(hi, float(v)))
    except (TypeError, ValueError):
        return default


def surface_of(doc, buffers, mat: dict, index: int, base_dir, warns: list) -> dict:
    """What a glTF material says that formCAD keeps: a material row, its colour, and the picture with the way it is laid."""
    pbr = mat.get("pbrMetallicRoughness") or {}
    ext = mat.get("extensions") or {}
    f = pbr.get("baseColorFactor")
    rgb = [round(linear_to_srgb(c), 4) for c in f[:3]] if f else None
    row = {"name": dress.looks.clean_name(mat.get("name")).lstrip("@ ").strip() or "Material %d" % (index + 1), "base_color": dress.hex_of(rgb or [1.0, 1.0, 1.0]),
           "metallic": unit_number(pbr.get("metallicFactor"), 1.0), "roughness": unit_number(pbr.get("roughnessFactor"), 1.0)}
    if mat.get("alphaMode") == "BLEND" and f and len(f) > 3:
        row["opacity"] = unit_number(f[3], 1.0)
    glass = ext.get("KHR_materials_transmission") or {}
    if glass:
        row["transmission"] = unit_number(glass.get("transmissionFactor"), 0.0)
        row["ior"] = max(1.0, unit_number((ext.get("KHR_materials_ior") or {}).get("ior"), 1.5, 2.5))
    coat = ext.get("KHR_materials_clearcoat") or {}
    if coat:
        row["clearcoat"], row["clearcoat_roughness"] = unit_number(coat.get("clearcoatFactor"), 0.0), unit_number(coat.get("clearcoatRoughnessFactor"), 0.0)
    glow = mat.get("emissiveFactor")
    if glow and max(glow) > 0:
        row["emissive"] = dress.hex_of([linear_to_srgb(c) for c in glow[:3]])
        row["emissive_intensity"] = unit_number((ext.get("KHR_materials_emissive_strength") or {}).get("emissiveStrength"), 1.0, 100.0)
    out = {"rgb": rgb, "row": row, "picture": None, "own": len(set(row) - {"name", "base_color", "metallic", "roughness"}) > 0 or "metallicFactor" in pbr and row["metallic"] > 0.0}
    tex = pbr.get("baseColorTexture")
    if isinstance(tex, dict):
        try:
            t = doc["textures"][tex["index"]]
            source = t.get("source", ((t.get("extensions") or {}).get("EXT_texture_webp") or {}).get("source"))
            image = doc["images"][source]
            data = image_bytes(doc, buffers, image, base_dir)
            dress.looks.sniff(data)
            if len(data) > dress.looks.MAX_PICTURE:
                raise ValueError("it is larger than %d MB" % (dress.looks.MAX_PICTURE >> 20))
            move = (tex.get("extensions") or {}).get("KHR_texture_transform") or {}
            out.update(picture=data, own=True, set=int(move.get("texCoord", tex.get("texCoord", 0))), move=move, title=image.get("name") or os.path.basename(str(image.get("uri") or "")[:200] if not str(image.get("uri") or "").startswith("data:") else "") or row["name"])
        except (KeyError, IndexError, TypeError, ValueError, OSError) as err:
            warns.append("The picture of the material \"%s\" could not be read (%s)." % (row["name"], err))
    return out


def image_bytes(doc, buffers, image: dict, base_dir) -> bytes:
    uri = image.get("uri")
    if uri is None:
        view = doc["bufferViews"][image["bufferView"]]
        buf = buffers[view["buffer"]]
        a, n = int(view.get("byteOffset", 0)), int(view["byteLength"])
        if a < 0 or n < 0 or a + n > len(buf):
            raise ValueError("it reaches past the end of its buffer")
        return bytes(buf[a:a + n])
    if uri.startswith("data:"):
        return base64.b64decode(uri.split(",", 1)[1], validate=False)
    data = dress.beside(base_dir, unquote(uri)) if base_dir else None
    if data is None:
        raise ValueError("%s is not beside the file" % os.path.basename(uri))
    return data


def places(raw, move: dict) -> np.ndarray:
    uv = raw.astype(np.float64)[:, :2]
    if raw.dtype.kind == "u":
        uv = uv / np.iinfo(raw.dtype).max
    if move:
        a, (sx, sy), (ox, oy) = float(move.get("rotation", 0.0)), move.get("scale", (1.0, 1.0)), move.get("offset", (0.0, 0.0))
        u, v = uv[:, 0] * sx, uv[:, 1] * sy
        uv = np.stack([math.cos(a) * u + math.sin(a) * v + ox, -math.sin(a) * u + math.cos(a) * v + oy], axis=1)
    return np.stack([uv[:, 0], 1.0 - uv[:, 1]], axis=1)


def look_rows(rows: list) -> list:
    return [{"material": s["row"], "first": a, "count": n, "picture": s.get("picture") if uv is not None else None, "uv": uv, "name": s.get("title")} for a, n, s, uv in rows if s.get("row")]


def joined(name: str, here: list) -> dict:
    """The primitives of one glTF mesh as one body, each a run of triangles with its own look."""
    at = 0
    vs, ts, us = [], [], []
    for v, t, _s, _uv in here:
        vs.append(v)
        ts.append(t + at)
        at += len(v)
    pos, tri = np.vstack(vs), np.vstack(ts)
    size = float(np.linalg.norm(np.ptp(pos, axis=0)))
    m, keep = dress.weld_kept(pos, tri, max(1e-7, size * 2e-6))
    a = b = 0
    for _v, t, s, uv in here:
        mine = keep[a:a + len(t)]
        us.append((b, int(mine.sum()), s, uv[mine] if uv is not None else None))
        a += len(t)
        b += int(mine.sum())
    return {"name": name, "mesh": m, "rgb": here[0][2]["rgb"], "looks": look_rows([r for r in us if r[1]])}


def read_gltf(data: bytes, base_dir=None) -> tuple:
    lim = limits()
    if len(data) > lim["file"]:
        raise MeshError("The file is larger than the %d MB limit%s." % (lim["file"] >> 20, lim["who"]))
    binary = data[:4] == b"glTF"
    try:
        if binary:
            doc, glb_bin = split_glb(data)
        else:
            if len(data) > lim["json"]:
                raise MeshError("The glTF JSON is larger than the %d MB limit%s." % (lim["json"] >> 20, lim["who"]))
            doc, glb_bin = json.loads(data.decode("utf-8")), None
    except RecursionError:
        raise MeshError("The glTF JSON nests too deeply.")
    except (ValueError, UnicodeDecodeError) as err:
        raise MeshError("The glTF file is damaged: its description cannot be read.") from err
    if not isinstance(doc, dict) or str((doc.get("asset") or {}).get("version", "")) != "2.0":
        raise MeshError("The file is not glTF 2.0.")
    if any(e in doc.get("extensionsRequired", []) for e in ("KHR_draco_mesh_compression", "EXT_meshopt_compression", "KHR_mesh_quantization")):
        raise MeshError("The file needs a compression extension (Draco, meshopt or quantization) that this reader does not implement.")
    buffers = load_buffers(doc, glb_bin, base_dir)
    nodes = doc.get("nodes", [])
    if len(nodes) > MAX_NODES:
        raise MeshError("The glTF file holds more than %d nodes." % MAX_NODES)
    scenes = doc.get("scenes", [])
    roots = scenes[doc.get("scene", 0)].get("nodes", []) if scenes else list(range(len(nodes)))
    mats = doc.get("materials", [])
    notes, warns = [], []
    parts = []
    total = [0, 0]
    visited = set()
    yup = np.array([[1.0, 0, 0, 0], [0, 0, -1.0, 0], [0, 1.0, 0, 0], [0, 0, 0, 1.0]])
    seen: dict = {}

    def surface(index) -> dict:
        if not isinstance(index, int) or not 0 <= index < len(mats):
            return {"rgb": None}
        if index not in seen:
            seen[index] = surface_of(doc, buffers, mats[index], index, base_dir, warns)
        return seen[index]

    def visit(index, parent, depth):
        if depth > MAX_DEPTH:
            raise MeshError("The glTF nodes nest too deeply.")
        if not isinstance(index, int) or isinstance(index, bool) or index < 0 or index >= len(nodes):
            raise MeshError("A glTF node refers to a node that does not exist.")
        if index in visited:
            raise MeshError("The glTF node graph is not a tree: node %d is reached twice." % index)
        visited.add(index)
        node = nodes[index]
        mat = parent @ node_matrix(node)
        if "mesh" in node:
            mesh = doc["meshes"][node["mesh"]]
            here = []
            for prim in mesh.get("primitives", []):
                mode = prim.get("mode", 4)
                if mode not in (4, 5, 6):
                    warns.append("A primitive of mode %s (points or lines) is skipped." % mode)
                    continue
                pos = accessor_array(doc, buffers, prim["attributes"]["POSITION"]).astype(np.float64)
                total[1] += len(pos)
                if total[1] > lim["vertices"]:
                    raise MeshError("The glTF file holds more than %d vertices%s." % (lim["vertices"], lim["who"]))
                if "indices" in prim:
                    idx = accessor_array(doc, buffers, prim["indices"]).reshape(-1).astype(np.int64)
                else:
                    idx = np.arange(len(pos), dtype=np.int64)
                if mode == 4:
                    idx = idx[: len(idx) // 3 * 3].reshape(-1, 3)
                elif mode == 5:
                    n = max(len(idx) - 2, 0)
                    swap = (np.arange(n) % 2).astype(bool)
                    first, second = idx[:n].copy(), idx[1:n + 1].copy()
                    first[swap], second[swap] = idx[1:n + 1][swap], idx[:n][swap]
                    idx = np.stack([first, second, idx[2:n + 2]], axis=1) if n else np.zeros((0, 3), dtype=np.int64)
                else:
                    n = max(len(idx) - 2, 0)
                    idx = np.stack([np.full(n, idx[0]) if n else idx[:0], idx[1:n + 1], idx[2:n + 2]], axis=1) if n else np.zeros((0, 3), dtype=np.int64)
                total[0] += len(idx)
                if total[0] > lim["triangles"]:
                    raise MeshError("The glTF file holds more than %d triangles%s." % (lim["triangles"], lim["who"]))
                if len(idx) and (idx.min() < 0 or idx.max() >= len(pos)):
                    raise MeshError("A glTF index refers to a vertex that does not exist.")
                world = (np.c_[pos, np.ones(len(pos))] @ mat.T)[:, :3]
                z_up = (np.c_[world, np.ones(len(world))] @ yup.T)[:, :3] * 1000.0
                s = surface(prim.get("material")) if len(idx) else {"rgb": None}
                uv = None
                if s.get("picture") is not None and "TEXCOORD_%d" % s["set"] in prim["attributes"]:
                    uv = places(accessor_array(doc, buffers, prim["attributes"]["TEXCOORD_%d" % s["set"]]), s["move"])
                    uv = uv[idx] if len(uv) == len(pos) else None
                here.append((z_up, idx, s, uv))
            name = node.get("name") or mesh.get("name") or "Body"
            plain = len({json.dumps(s["row"], sort_keys=True) if s.get("row") else "" for _v, _t, s, _u in here}) < 2 and not any(s.get("picture") for _v, _t, s, _u in here)
            if len(here) > 1 and not plain:
                parts.append(joined(name, here))
            else:
                parts.extend({"name": name, "mesh": Mesh(v, t), "rgb": s["rgb"], "looks": look_rows([(0, len(t), s, u)]) if s.get("own") else []} for v, t, s, u in here)
        for child in node.get("children", []):
            visit(child, mat, depth + 1)

    for r in roots:
        visit(r, np.eye(4), 0)
    if not parts:
        raise MeshError("The glTF file holds no triangle meshes.")
    notes.append("glTF is metres and Y up; the geometry was scaled by 1000 and turned to Z up.")
    return parts, {"unit": "m", "unit_mm": 1000.0, "notes": notes, "warnings": warns, "form": "glb" if binary else "gltf"}
