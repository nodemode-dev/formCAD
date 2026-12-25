import datetime
import io
import os
import posixpath
import uuid
import xml.etree.ElementTree as ET
import zipfile
import zlib

VERSIONS = ("2.1", "3.0")
MAX_TOPICS = 5000
MAX_BYTES = 512 * 1024 * 1024
MAX_OPEN = 1024 * 1024 * 1024
MAX_TEXT = 32 * 1024 * 1024
MAX_FILES = 50000
TOPIC_KEYS = ("ReferenceLink", "ReferenceLinks", "Title", "Priority", "Index", "Labels", "CreationDate", "CreationAuthor", "ModifiedDate", "ModifiedAuthor", "DueDate", "AssignedTo", "Stage",
              "Description", "BimSnippet", "DocumentReference", "DocumentReferences", "RelatedTopic", "RelatedTopics", "Comments", "Viewpoints")
VIS_KEYS = ("Components", "OrthogonalCamera", "PerspectiveCamera", "Lines", "ClippingPlanes", "Bitmap", "Bitmaps")


class BcfError(ValueError):
    pass


def now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat()


def _local(tag: str) -> str:
    return tag.split("}", 1)[1] if tag.startswith("{") else tag


def _kids(el, name: str) -> list:
    return [c for c in list(el) if _local(c.tag) == name] if el is not None else []


def _kid(el, name: str):
    k = _kids(el, name)
    return k[0] if k else None


def _txt(el, name: str) -> str:
    k = _kid(el, name)
    return (k.text or "").strip() if k is not None else ""


def _bool(v, default=None):
    if v is None:
        return default
    return str(v).strip().lower() in ("true", "1")


def _raw(el) -> str:
    return ET.tostring(el, encoding="unicode")


def _g(v) -> str:
    v = (v or "").strip()
    return v.lower() if len(v) == 36 and v.count("-") == 4 else v


def _xyz(el):
    if el is None:
        return None
    try:
        return [float(_txt(el, "X")), float(_txt(el, "Y")), float(_txt(el, "Z"))]
    except ValueError:
        return None


def _comp(el) -> dict:
    c = {"ifc": el.get("IfcGuid") or ""}
    if _txt(el, "OriginatingSystem"):
        c["system"] = _txt(el, "OriginatingSystem")
    if _txt(el, "AuthoringToolId"):
        c["tool"] = _txt(el, "AuthoringToolId")
    return c


def _camera(el, kind: str) -> dict:
    cam = {"kind": kind, "position": _xyz(_kid(el, "CameraViewPoint")), "direction": _xyz(_kid(el, "CameraDirection")), "up": _xyz(_kid(el, "CameraUpVector"))}
    if kind == "perspective":
        cam["fov"] = float(_txt(el, "FieldOfView") or 60.0)
    else:
        cam["scale"] = float(_txt(el, "ViewToWorldScale") or 1.0)
    if _txt(el, "AspectRatio"):
        cam["aspect"] = float(_txt(el, "AspectRatio"))
    return cam


def read_visinfo(data: bytes) -> dict:
    root = ET.fromstring(data)
    comps = _kid(root, "Components")
    vp = {"guid": _g(root.get("Guid")), "camera": None, "components": None if comps is None else {"selection": [], "exceptions": [], "default_visibility": None, "hints": None, "coloring": [], "extra": []},
          "lines": [], "clipping": [], "bitmaps": [], "extra": []}
    C = vp["components"]

    def hints(h):
        return None if h is None else {"spaces": _bool(h.get("SpacesVisible"), False), "boundaries": _bool(h.get("SpaceBoundariesVisible"), False), "openings": _bool(h.get("OpeningsVisible"), False)}

    if comps is not None:
        C["hints"] = hints(_kid(comps, "ViewSetupHints"))
        C["selection"] = [_comp(c) for c in _kids(_kid(comps, "Selection"), "Component")]
        vis = _kid(comps, "Visibility")
        if vis is not None:
            C["default_visibility"] = _bool(vis.get("DefaultVisibility"), None)
            if C["hints"] is None:
                C["hints"] = hints(_kid(vis, "ViewSetupHints"))
            C["exceptions"] = [_comp(c) for c in _kids(_kid(vis, "Exceptions"), "Component")]
        for col in _kids(_kid(comps, "Coloring"), "Color"):
            inner = _kid(col, "Components")
            C["coloring"].append({"color": (col.get("Color") or "").upper(), "components": [_comp(c) for c in _kids(inner if inner is not None else col, "Component")]})
        old = _kids(comps, "Component")
        if old:
            shown = [_comp(c) for c in old if _bool(c.get("Visible"), True)]
            hidden = [_comp(c) for c in old if not _bool(c.get("Visible"), True)]
            C["selection"] += [_comp(c) for c in old if _bool(c.get("Selected"), False)]
            if C["default_visibility"] is None:
                C["default_visibility"] = not (shown and not hidden)
                C["exceptions"] = shown if (shown and not hidden) else hidden
        known = ("ViewSetupHints", "Selection", "Visibility", "Coloring", "Component")
        C["extra"] = [_raw(c) for c in comps if _local(c.tag) not in known]
    for kind, tag in (("orthogonal", "OrthogonalCamera"), ("perspective", "PerspectiveCamera")):
        el = _kid(root, tag)
        if el is not None:
            vp["camera"] = _camera(el, kind)
    for ln in _kids(_kid(root, "Lines"), "Line"):
        vp["lines"].append([_xyz(_kid(ln, "StartPoint")), _xyz(_kid(ln, "EndPoint"))])
    for cp in _kids(_kid(root, "ClippingPlanes"), "ClippingPlane"):
        vp["clipping"].append({"location": _xyz(_kid(cp, "Location")), "direction": _xyz(_kid(cp, "Direction"))})
    bms = _kids(_kid(root, "Bitmaps"), "Bitmap") + _kids(root, "Bitmap")
    for b in bms:
        vp["bitmaps"].append({"format": (_txt(b, "Format") or _txt(b, "Bitmap") or "png").lower(), "ref": _txt(b, "Reference"), "location": _xyz(_kid(b, "Location")),
                              "normal": _xyz(_kid(b, "Normal")), "up": _xyz(_kid(b, "Up")), "height": float(_txt(b, "Height") or 0.0)})
    vp["extra"] = [_raw(c) for c in root if _local(c.tag) not in VIS_KEYS]
    vp["selection"] = [c["ifc"] for c in C["selection"] if c.get("ifc")] if C else []
    return vp


def read_markup(data: bytes, version: str) -> dict:
    root = ET.fromstring(data)
    tp = _kid(root, "Topic")
    if tp is None:
        raise BcfError("A topic has no Topic element.")
    t = {"guid": _g(tp.get("Guid")) or str(uuid.uuid4()), "type": tp.get("TopicType") or "", "status": tp.get("TopicStatus") or "", "server_id": tp.get("ServerAssignedId") or "",
         "title": _txt(tp, "Title"), "priority": _txt(tp, "Priority"), "index": _txt(tp, "Index"), "created": _txt(tp, "CreationDate"), "author": _txt(tp, "CreationAuthor"),
         "modified": _txt(tp, "ModifiedDate"), "modified_author": _txt(tp, "ModifiedAuthor"), "due": _txt(tp, "DueDate"), "assigned": _txt(tp, "AssignedTo"), "stage": _txt(tp, "Stage"),
         "description": _txt(tp, "Description"), "frame": "bcf"}
    t["links"] = [(e.text or "").strip() for e in _kids(tp, "ReferenceLink") + _kids(_kid(tp, "ReferenceLinks"), "ReferenceLink") if (e.text or "").strip()]
    labels = _kids(_kid(tp, "Labels"), "Label") if _kid(_kid(tp, "Labels"), "Label") is not None else _kids(tp, "Labels")
    t["labels"] = [(e.text or "").strip() for e in labels if (e.text or "").strip()]
    sn = _kid(tp, "BimSnippet")
    t["snippet"] = None if sn is None else {"type": sn.get("SnippetType") or "", "external": _bool(sn.get("IsExternal") or sn.get("isExternal"), False), "reference": _txt(sn, "Reference"),
                                            "schema": _txt(sn, "ReferenceSchema")}
    docs = []
    for d in _kids(tp, "DocumentReference") + _kids(_kid(tp, "DocumentReferences"), "DocumentReference"):
        docs.append({"guid": _g(d.get("Guid")), "external": _bool(d.get("isExternal") or d.get("IsExternal"), False), "ref": _txt(d, "ReferencedDocument"), "doc_guid": _txt(d, "DocumentGuid"),
                     "url": _txt(d, "Url"), "description": _txt(d, "Description")})
    t["docs"] = docs
    t["related"] = [_g(e.get("Guid")) for e in _kids(tp, "RelatedTopic") + _kids(_kid(tp, "RelatedTopics"), "RelatedTopic") if e.get("Guid")]
    t["extra"] = [_raw(c) for c in tp if _local(c.tag) not in TOPIC_KEYS]
    host = _kid(tp, "Comments") if version == "3.0" else root
    t["comments"] = []
    for c in _kids(host, "Comment"):
        v = _kid(c, "Viewpoint")
        t["comments"].append({"guid": _g(c.get("Guid")) or str(uuid.uuid5(uuid.NAMESPACE_URL, t["guid"] + "/c/" + _txt(c, "Date") + _txt(c, "Author"))), "date": _txt(c, "Date"),
                              "author": _txt(c, "Author"), "text": _txt(c, "Comment"), "viewpoint": _g(v.get("Guid")) if v is not None else "", "modified": _txt(c, "ModifiedDate"), "modified_author": _txt(c, "ModifiedAuthor")})
    vhost = _kids(_kid(tp, "Viewpoints"), "ViewPoint") if version == "3.0" else _kids(root, "Viewpoints")
    t["viewpoints"] = [{"guid": _g(v.get("Guid")), "file": _txt(v, "Viewpoint"), "snapshot": _txt(v, "Snapshot"), "index": _txt(v, "Index")} for v in vhost]
    files = []
    hd = _kid(root, "Header")
    for f in _kids(_kid(hd, "Files"), "File") + _kids(hd, "File"):
        files.append({"ifc_project": f.get("IfcProject") or "", "ifc_spatial": f.get("IfcSpatialStructureElement") or "", "external": _bool(f.get("IsExternal") or f.get("isExternal"), True),
                      "filename": _txt(f, "Filename"), "date": _txt(f, "Date"), "reference": _txt(f, "Reference")})
    t["header_files"] = files
    t["markup_extra"] = [_raw(c) for c in root if _local(c.tag) not in ("Header", "Topic", "Comment", "Viewpoints")]
    return t


def read(path: str, files_dir: str = "") -> dict:
    try:
        return _read(path, files_dir)
    except BcfError:
        raise
    except (ET.ParseError, ValueError, LookupError, TypeError, AttributeError, RuntimeError, OSError, EOFError, zipfile.BadZipFile, zlib.error) as err:
        raise BcfError("The BCF file could not be read; it is damaged.") from err


def _read(path: str, files_dir: str = "") -> dict:
    if not os.path.isfile(path):
        raise BcfError("The BCF file was not found.")
    if os.path.getsize(path) > MAX_BYTES:
        raise BcfError("A BCF file is at most 512 MB.")
    try:
        z = zipfile.ZipFile(path)
    except zipfile.BadZipFile:
        raise BcfError("The file is not a BCF archive (a zip of topic folders).")
    with z:
        names = [n for n in z.namelist() if not n.endswith("/")]
        for n in names:
            if n.startswith("/") or ".." in n.split("/") or "\\" in n or ":" in n or "\x00" in n:
                raise BcfError("The BCF archive holds a file outside its own folders: %s" % n[:200])
        if len(names) > MAX_FILES or sum(i.file_size for i in z.infolist()) > MAX_OPEN:
            raise BcfError("The BCF archive unpacks to more than FormCAD accepts.")
        for i in z.infolist():
            if i.filename.lower().endswith((".bcf", ".bcfv", ".bcfp", ".version")) and i.file_size > MAX_TEXT:
                raise BcfError("A part of the BCF archive is larger than FormCAD accepts.")
        version = "2.1"
        if "bcf.version" in names:
            v = ET.fromstring(z.read("bcf.version"))
            version = (v.get("VersionId") or _txt(v, "DetailedVersion") or "2.1").strip()
        if version.startswith("3"):
            version = "3.0"
        elif version.startswith("2"):
            version = "2.1"
        else:
            raise BcfError("FormCAD reads BCF 2.1 and 3.0; this file is BCF %s." % version)
        project = {"id": "", "name": ""}
        for pn in ("project.bcfp", "project.bcfp.xml"):
            if pn in names:
                p = ET.fromstring(z.read(pn))
                pr = _kid(p, "Project")
                if pr is not None:
                    project = {"id": pr.get("ProjectId") or "", "name": _txt(pr, "Name")}
        topics, kept = [], []
        folders = sorted({n.split("/")[0] for n in names if "/" in n and n.split("/")[1] == "markup.bcf"})
        for f in folders[:MAX_TOPICS]:
            t = read_markup(z.read(f + "/markup.bcf"), version)
            t["folder"] = f
            if t["guid"] != f:
                t["guid"] = t["guid"] or f
            for vp in t["viewpoints"]:
                fn = posixpath.join(f, vp["file"]) if vp["file"] else ""
                mine = vp["guid"]
                if fn in names:
                    vp.update(read_visinfo(z.read(fn)))
                vp["guid"] = mine or vp.get("guid") or str(uuid.uuid5(uuid.NAMESPACE_URL, t["guid"] + "/" + (vp["file"] or "viewpoint")))
            topics.append(t)
        known = {"bcf.version", "project.bcfp"}
        for n in names:
            parts = n.split("/")
            if n in known or (len(parts) == 2 and parts[0] in folders and (parts[1] == "markup.bcf" or parts[1].endswith(".bcfv"))):
                continue
            kept.append(n)
            if files_dir:
                target = os.path.join(files_dir, *parts)
                os.makedirs(os.path.dirname(target), exist_ok=True)
                with open(target, "wb") as fh:
                    fh.write(z.read(n))
    return {"version": version, "project": project, "topics": topics, "files": kept, "path": path}


def _view_id(t: dict, i: int) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "%s/viewpoint/%d" % (t["guid"], i)))


def _when(t: dict) -> float:
    try:
        return datetime.datetime.fromisoformat(str(t.get("modified") or t.get("created") or "").replace("Z", "+00:00")).astimezone().timestamp()
    except ValueError:
        return 0.0


def join(mine: list, theirs: list) -> tuple:
    """Topics of an opened file laid over the project's own: the later version of a topic counts, comments and views of
    both stay, and a topic the file does not hold is kept."""
    out = {t["guid"]: t for t in mine}
    told = {"added": 0, "updated": 0, "kept": 0}
    for t in theirs:
        own = out.get(t["guid"])
        if own is None:
            out[t["guid"]] = t
            told["added"] += 1
            continue
        first, second = (t, own) if _when(t) >= _when(own) else (own, t)
        new = {**second, **first}
        new["folder"], new["model"] = t.get("folder") or t["guid"], own.get("model") or ""
        said = {c.get("guid") or (c.get("author"), c.get("text")): c for x in (second, first) for c in x.get("comments") or []}
        new["comments"] = sorted(said.values(), key=lambda c: str(c.get("date") or ""))
        views = {v.get("guid") or _view_id(t, i): v for x in (second, first) for i, v in enumerate(x.get("viewpoints") or [])}
        new["viewpoints"] = [{**v, "guid": g} for g, v in views.items()]
        told["updated"] += len(said) != len(own.get("comments") or []) or any((new.get(k) or "") != (own.get(k) or "") for k in ("status", "title", "description", "priority", "assigned", "labels"))
        out[t["guid"]] = new
    told["kept"] = len(out) - len(theirs)
    return list(out.values()), told


def frame(vp: dict, o: list, inward: bool) -> None:
    def f(p):
        if not p:
            return p
        return [p[i] * 1000.0 - o[i] for i in range(3)] if inward else [(p[i] + o[i]) / 1000.0 for i in range(3)]

    cam = vp.get("camera")
    if cam and cam.get("position"):
        cam["position"] = f(cam["position"])
    for c in vp.get("clipping") or []:
        c["location"] = f(c.get("location"))
    vp["lines"] = [[f(a), f(b)] for a, b in vp.get("lines") or []]
    for b in vp.get("bitmaps") or []:
        b["location"] = f(b.get("location"))


def _sub(parent, tag: str, text=None, **attrs):
    e = ET.SubElement(parent, tag, {k: v for k, v in attrs.items() if v not in (None, "")})
    if text not in (None, ""):
        e.text = str(text)
    return e


def _opt(parent, tag: str, text) -> None:
    if text not in (None, ""):
        _sub(parent, tag, text)


def _dt(v) -> str:
    v = str(v or "").strip()
    if len(v) == 10 and v[4] == "-" and v[7] == "-":
        return v + "T00:00:00Z"
    return v.replace(" ", "T", 1) if len(v) >= 19 and v[10] == " " else v


def _point(parent, tag: str, p) -> None:
    e = _sub(parent, tag)
    for k, v in zip("XYZ", p or [0.0, 0.0, 0.0]):
        _sub(e, k, repr(float(v)))


def _extra(parent, rows: list) -> None:
    for r in rows or []:
        try:
            parent.append(ET.fromstring(r))
        except ET.ParseError:
            pass


def _component(parent, c: dict) -> None:
    e = _sub(parent, "Component", IfcGuid=c.get("ifc") or None)
    _opt(e, "OriginatingSystem", c.get("system"))
    _opt(e, "AuthoringToolId", c.get("tool"))


def _tostr(root) -> bytes:
    ET.indent(root)
    return b'<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="utf-8")


def write_visinfo(vp: dict, version: str) -> bytes:
    root = ET.Element("VisualizationInfo", {"Guid": vp.get("guid") or str(uuid.uuid4())})
    C = vp.get("components") or {"selection": [{"ifc": g} for g in vp.get("selection") or []]}
    sel, exc, col = C.get("selection") or [], C.get("exceptions") or [], C.get("coloring") or []
    dv, hints = C.get("default_visibility"), C.get("hints")
    comps = _sub(root, "Components")

    def put_hints(parent):
        if hints:
            _sub(parent, "ViewSetupHints", SpacesVisible=str(bool(hints.get("spaces"))).lower(), SpaceBoundariesVisible=str(bool(hints.get("boundaries"))).lower(),
                 OpeningsVisible=str(bool(hints.get("openings"))).lower())

    if version == "2.1":
        put_hints(comps)
    if sel:
        s = _sub(comps, "Selection")
        for c in sel:
            _component(s, c)
    if version == "2.1" or dv is not None or exc or hints:
        vis = _sub(comps, "Visibility", DefaultVisibility=str(True if dv is None else bool(dv)).lower())
        if version == "3.0":
            put_hints(vis)
        if exc:
            ex = _sub(vis, "Exceptions")
            for c in exc:
                _component(ex, c)
    if col:
        cl = _sub(comps, "Coloring")
        for g in col:
            ce = _sub(cl, "Color", Color=g.get("color") or "FFFF0000")
            host = _sub(ce, "Components") if version == "3.0" else ce
            for c in g.get("components") or []:
                _component(host, c)
    _extra(comps, C.get("extra"))
    if vp.get("components") is None and not sel:
        root.remove(comps)
    cam = vp.get("camera")
    if cam and cam.get("position"):
        tag = "PerspectiveCamera" if cam.get("kind", "perspective") == "perspective" else "OrthogonalCamera"
        ce = _sub(root, tag)
        _point(ce, "CameraViewPoint", cam["position"])
        _point(ce, "CameraDirection", cam.get("direction") or [0.0, 1.0, 0.0])
        _point(ce, "CameraUpVector", cam.get("up") or [0.0, 0.0, 1.0])
        if tag == "PerspectiveCamera":
            fov = float(cam.get("fov") or 60.0)
            _sub(ce, "FieldOfView", repr(min(max(fov, 45.0), 60.0) if version == "2.1" else fov))
        else:
            _sub(ce, "ViewToWorldScale", repr(float(cam.get("scale") or 1.0)))
        if version == "3.0":
            _sub(ce, "AspectRatio", repr(float(cam.get("aspect") or 1.0)))
    elif version == "3.0":
        ce = _sub(root, "PerspectiveCamera")
        _point(ce, "CameraViewPoint", [0.0, -10.0, 5.0])
        _point(ce, "CameraDirection", [0.0, 1.0, -0.5])
        _point(ce, "CameraUpVector", [0.0, 0.0, 1.0])
        _sub(ce, "FieldOfView", "60.0")
        _sub(ce, "AspectRatio", "1.0")
    if vp.get("lines"):
        ls = _sub(root, "Lines")
        for a, b in vp["lines"]:
            ln = _sub(ls, "Line")
            _point(ln, "StartPoint", a)
            _point(ln, "EndPoint", b)
    if vp.get("clipping"):
        cs = _sub(root, "ClippingPlanes")
        for c in vp["clipping"]:
            cp = _sub(cs, "ClippingPlane")
            _point(cp, "Location", c["location"])
            _point(cp, "Direction", c["direction"])
    if vp.get("bitmaps"):
        host = _sub(root, "Bitmaps") if version == "3.0" else root
        for b in vp["bitmaps"]:
            be = _sub(host, "Bitmap")
            _sub(be, "Format" if version == "3.0" else "Bitmap", (b.get("format") or "png") if version == "3.0" else (b.get("format") or "png").upper())
            _sub(be, "Reference", b.get("ref") or "")
            _point(be, "Location", b.get("location"))
            _point(be, "Normal", b.get("normal") or [0.0, 0.0, 1.0])
            _point(be, "Up", b.get("up") or [0.0, 1.0, 0.0])
            _sub(be, "Height", repr(float(b.get("height") or 1.0)))
    _extra(root, vp.get("extra"))
    return _tostr(root)


def write_markup(t: dict, version: str) -> bytes:
    root = ET.Element("Markup")
    hf = t.get("header_files") or []
    if hf:
        hd = _sub(root, "Header")
        host = _sub(hd, "Files") if version == "3.0" else hd
        for f in hf:
            ext = "IsExternal" if version == "3.0" else "isExternal"
            fe = _sub(host, "File", IfcProject=f.get("ifc_project") or None, IfcSpatialStructureElement=f.get("ifc_spatial") or None, **{ext: str(bool(f.get("external", True))).lower()})
            _opt(fe, "Filename", f.get("filename"))
            _opt(fe, "Date", f.get("date"))
            _opt(fe, "Reference", f.get("reference"))
    v3 = version == "3.0"
    tp = _sub(root, "Topic", Guid=t["guid"], TopicType=t.get("type") or ("Issue" if v3 else None), TopicStatus=t.get("status") or ("Open" if v3 else None),
              ServerAssignedId=(t.get("server_id") or None) if v3 else None)
    links = [x for x in t.get("links") or [] if x]
    if links:
        host = _sub(tp, "ReferenceLinks") if version == "3.0" else tp
        for x in links:
            _sub(host, "ReferenceLink", x)
    _sub(tp, "Title", t.get("title") or "Issue")
    _opt(tp, "Priority", t.get("priority"))
    _opt(tp, "Index", t.get("index"))
    labels = [x for x in t.get("labels") or [] if x]
    if labels:
        if version == "3.0":
            lb = _sub(tp, "Labels")
            for x in labels:
                _sub(lb, "Label", x)
        else:
            for x in labels:
                _sub(tp, "Labels", x)
    _sub(tp, "CreationDate", _dt(t.get("created")) or now())
    _sub(tp, "CreationAuthor", t.get("author") or "FormCAD")
    _opt(tp, "ModifiedDate", _dt(t.get("modified")))
    _opt(tp, "ModifiedAuthor", t.get("modified_author"))
    _opt(tp, "DueDate", _dt(t.get("due")))
    _opt(tp, "AssignedTo", t.get("assigned"))
    _opt(tp, "Stage", t.get("stage"))
    _opt(tp, "Description", t.get("description"))
    sn = t.get("snippet")
    if sn and sn.get("reference"):
        ext = "IsExternal" if version == "3.0" else "isExternal"
        se = _sub(tp, "BimSnippet", SnippetType=sn.get("type") or "JSON", **{ext: str(bool(sn.get("external"))).lower()})
        _sub(se, "Reference", sn["reference"])
        _sub(se, "ReferenceSchema", sn.get("schema") or "")
    docs = t.get("docs") or []
    if docs:
        host = _sub(tp, "DocumentReferences") if version == "3.0" else tp
        for d in docs:
            if version == "3.0":
                de = _sub(host, "DocumentReference", Guid=d.get("guid") or str(uuid.uuid4()))
                if d.get("doc_guid"):
                    _sub(de, "DocumentGuid", d["doc_guid"])
                elif d.get("url") or d.get("ref"):
                    _sub(de, "Url", d.get("url") or d.get("ref"))
            else:
                de = _sub(host, "DocumentReference", Guid=d.get("guid") or None, isExternal=str(bool(d.get("external"))).lower())
                _opt(de, "ReferencedDocument", d.get("ref") or d.get("url") or (("../Documents/" + d["doc_guid"]) if d.get("doc_guid") else ""))
            _opt(de, "Description", d.get("description"))
    rel = [g for g in t.get("related") or [] if g]
    if rel:
        host = _sub(tp, "RelatedTopics") if version == "3.0" else tp
        for g in rel:
            _sub(host, "RelatedTopic", Guid=g)
    _extra(tp, t.get("extra"))

    def comment(parent, c):
        ce = _sub(parent, "Comment", Guid=c.get("guid") or str(uuid.uuid4()))
        _sub(ce, "Date", _dt(c.get("date")) or now())
        _sub(ce, "Author", c.get("author") or "FormCAD")
        if version == "2.1" or c.get("text"):
            _sub(ce, "Comment", c.get("text") or "")
        if c.get("viewpoint"):
            _sub(ce, "Viewpoint", Guid=c["viewpoint"])
        _opt(ce, "ModifiedDate", _dt(c.get("modified")))
        _opt(ce, "ModifiedAuthor", c.get("modified_author"))

    def viewpoint(parent, tag, v):
        ve = _sub(parent, tag, Guid=v["guid"])
        _opt(ve, "Viewpoint", v.get("file"))
        _opt(ve, "Snapshot", v.get("snapshot"))
        _opt(ve, "Index", v.get("index"))

    cs = t.get("comments") or []
    vs = t.get("viewpoints") or []
    if version == "3.0":
        if cs:
            host = _sub(tp, "Comments")
            for c in cs:
                comment(host, c)
        if vs:
            host = _sub(tp, "Viewpoints")
            for v in vs:
                viewpoint(host, "ViewPoint", v)
    else:
        for c in cs:
            comment(root, c)
        for v in vs:
            viewpoint(root, "Viewpoints", v)
    _extra(root, t.get("markup_extra"))
    return _tostr(root)


def prepare(t: dict) -> dict:
    t = dict(t)
    t["guid"] = t.get("guid") or str(uuid.uuid4())
    out = []
    for i, v in enumerate(t.get("viewpoints") or []):
        v = dict(v)
        v["guid"] = v.get("guid") or _view_id(t, i)
        pair = v.get("selection") or []
        if t.get("type") == "Clash" and not v.get("components") and len(pair) == 2:
            rows = [{"ifc": g, "system": "FormCAD"} for g in pair]
            v["components"] = {"selection": rows, "exceptions": [], "default_visibility": True, "hints": None, "extra": [], "coloring": [{"color": c, "components": [r]} for c, r in zip(("FFE5484D", "FF30A46C"), rows)]}
        if not v.get("file"):
            v["file"] = "viewpoint.bcfv" if i == 0 else "%s.bcfv" % v["guid"]
        out.append(v)
    t["viewpoints"] = out
    return t


def write(path: str, topics: list, version: str = "3.0", project: dict | None = None, files_dir: str = "", files: list | None = None) -> dict:
    if version not in VERSIONS:
        raise BcfError("FormCAD writes BCF 2.1 and 3.0.")
    if not path.lower().endswith((".bcf", ".bcfzip")):
        raise BcfError("A BCF file ends in .bcf or .bcfzip.")
    project = project or {}
    buf = io.BytesIO()
    written = 0
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        v = ET.Element("Version", {"VersionId": version})
        if version == "2.1":
            _sub(v, "DetailedVersion", "2.1")
        z.writestr("bcf.version", _tostr(v))
        pid = project.get("id") or str(uuid.uuid4())
        if version == "3.0":
            p = ET.Element("ProjectInfo")
            pe = _sub(p, "Project", ProjectId=pid)
            _sub(pe, "Name", project.get("name") or "FormCAD")
        else:
            p = ET.Element("ProjectExtension")
            pe = _sub(p, "Project", ProjectId=pid)
            _sub(pe, "Name", project.get("name") or "FormCAD")
            _sub(p, "ExtensionSchema", "")
        z.writestr("project.bcfp", _tostr(p))
        used = {"types": set(), "status": set(), "priority": set(), "labels": set(), "users": set(), "stages": set(), "snippets": set()}
        for t in topics[:MAX_TOPICS]:
            t = prepare(t)
            folder = t["guid"]
            z.writestr(folder + "/markup.bcf", write_markup(t, version))
            for vp in t["viewpoints"]:
                z.writestr(folder + "/" + vp["file"], write_visinfo(vp, version))
            used["types"].add(t.get("type") or "Issue")
            used["status"].add(t.get("status") or "Open")
            for k, key in (("priority", "priority"), ("stages", "stage")):
                if t.get(key):
                    used[k].add(t[key])
            used["labels"].update(x for x in t.get("labels") or [] if x)
            used["users"].update(x for x in [t.get("author"), t.get("assigned"), t.get("modified_author")] + [c.get("author") for c in t.get("comments") or []] if x)
            if (t.get("snippet") or {}).get("type"):
                used["snippets"].add(t["snippet"]["type"])
            written += 1
        extra = list(files or [])
        if version == "3.0" and "extensions.xml" not in extra:
            ex = ET.Element("Extensions")
            for tag, item, key in (("TopicTypes", "TopicType", "types"), ("TopicStatuses", "TopicStatus", "status"), ("Priorities", "Priority", "priority"), ("TopicLabels", "TopicLabel", "labels"),
                                   ("Users", "User", "users"), ("SnippetTypes", "SnippetType", "snippets"), ("Stages", "Stage", "stages")):
                if used[key]:
                    host = _sub(ex, tag)
                    for x in sorted(used[key]):
                        _sub(host, item, x)
            z.writestr("extensions.xml", _tostr(ex))
        moved = {t.get("folder"): t["guid"] for t in topics if t.get("folder") and t.get("guid") and t["folder"] != t["guid"]}
        for n in extra:
            src = os.path.join(files_dir, *n.split("/")) if files_dir else ""
            if src and os.path.isfile(src):
                head, _, rest = n.partition("/")
                z.write(src, (moved[head] + "/" + rest) if rest and head in moved else n)
    tmp = path + ".part"
    with open(tmp, "wb") as fh:
        fh.write(buf.getvalue())
    os.replace(tmp, path)
    return {"path": path, "version": version, "topics": written, "bytes": os.path.getsize(path)}
