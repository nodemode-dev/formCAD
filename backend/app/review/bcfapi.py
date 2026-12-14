import base64
import copy
import hashlib
import json
import os
import uuid

import httpx

from app.review import bcf as BX

TIMEOUT = 20.0


class ApiError(RuntimeError):
    def __init__(self, message: str, status: int = 502):
        super().__init__(message)
        self.status = status


def _secret(url: str) -> str:
    return "bcfapi-" + hashlib.sha256(url.rstrip("/").encode()).hexdigest()[:16]


def _token(url: str) -> str:
    from app.services import secrets

    tok = secrets.get(_secret(url))
    if not tok:
        raise ApiError("No access token for %s is stored on this computer; connect again." % url, 401)
    return tok


def _req(method: str, url: str, token: str = "", body=None, raw: bool = False):
    head = {"Accept": "application/json"}
    if token:
        head["Authorization"] = "Bearer " + token
    try:
        r = httpx.request(method, url, json=body, headers=head, timeout=TIMEOUT, trust_env=False, follow_redirects=False)
    except httpx.HTTPError as err:
        raise ApiError("The BCF server at %s cannot be reached: %s" % (url.split("/bcf/")[0], err.__class__.__name__), 503)
    if r.status_code in (401, 403):
        raise ApiError("The BCF server refused the access token (%d)." % r.status_code, 401)
    if r.status_code == 404:
        raise ApiError("The BCF server has no %s." % url.split("/bcf/", 1)[-1], 404)
    if r.status_code >= 400:
        try:
            msg = r.json().get("message") or r.text[:200]
        except ValueError:
            msg = r.text[:200]
        raise ApiError("The BCF server answered %d: %s" % (r.status_code, msg), 502)
    if raw:
        return r.content
    if not r.content:
        return None
    try:
        return r.json()
    except ValueError:
        raise ApiError("The BCF server did not answer with JSON.", 502)


def discover(url: str) -> dict:
    root = url.rstrip("/")
    if not root.startswith(("http://", "https://")):
        raise ApiError("A BCF server address starts with http:// or https://.", 400)
    for path, key in (("/foundation/versions", "versions"), ("/bcf/versions", "versions")):
        try:
            got = _req("GET", root + path)
        except ApiError as err:
            if err.status in (404, 502):
                continue
            raise
        rows = got.get(key) if isinstance(got, dict) else got
        for want in ("3.0", "2.1"):
            for v in rows or []:
                if (v.get("api_id") in (None, "bcf")) and str(v.get("version_id")) == want:
                    base = (v.get("api_base_url") or "").rstrip("/") or (root + "/bcf/" + want)
                    return {"url": root, "version": want, "base": base}
    raise ApiError("No BCF API 2.1 or 3.0 was found at %s." % root, 404)


def projects(url: str, token: str) -> list:
    d = discover(url)
    return [{"id": p.get("project_id"), "name": p.get("name")} for p in _req("GET", d["base"] + "/projects", token) or []]


def connect(b: dict, url: str, project: str, token: str) -> dict:
    from app.services import secrets

    d = discover(url)
    p = _req("GET", "%s/projects/%s" % (d["base"], project), token)
    secrets.put(_secret(d["url"]), token)
    b["server"] = {"url": d["url"], "base": d["base"], "version": d["version"], "project": project, "name": (p or {}).get("name") or project, "seen": {}, "server_mod": {}}
    return {k: v for k, v in b["server"].items() if k not in ("seen", "server_mod")}


def _pt(p):
    return {"x": p[0], "y": p[1], "z": p[2]} if p else None


def _xyz(p):
    return [float(p["x"]), float(p["y"]), float(p["z"])] if p else None


def _comps(rows):
    return [{k2: v for k2, v in (("ifc", c.get("ifc_guid")), ("system", c.get("originating_system")), ("tool", c.get("authoring_tool_id"))) if v} for c in rows or []]


def _comps_out(rows):
    return [{k2: v for k2, v in (("ifc_guid", c.get("ifc")), ("originating_system", c.get("system")), ("authoring_tool_id", c.get("tool"))) if v} for c in rows or []]


def topic_out(t: dict) -> dict:
    out = {"guid": t["guid"], "topic_type": t.get("type") or None, "topic_status": t.get("status") or None, "title": t.get("title") or "Issue", "priority": t.get("priority") or None,
           "labels": t.get("labels") or [], "assigned_to": t.get("assigned") or None, "stage": t.get("stage") or None, "description": t.get("description") or None,
           "due_date": t.get("due") or None, "reference_links": t.get("links") or []}
    sn = t.get("snippet")
    if sn and sn.get("reference"):
        out["bim_snippet"] = {"snippet_type": sn.get("type") or "JSON", "is_external": bool(sn.get("external")), "reference": sn["reference"], "reference_schema": sn.get("schema") or ""}
    return out


def topic_in(j: dict) -> dict:
    sn = j.get("bim_snippet")
    return {"guid": BX._g(j.get("guid")), "server_id": str(j.get("server_assigned_id") or ""), "type": j.get("topic_type") or "", "status": j.get("topic_status") or "", "title": j.get("title") or "",
            "priority": j.get("priority") or "", "index": str(j.get("index") or ""), "labels": list(j.get("labels") or []), "created": j.get("creation_date") or "", "author": j.get("creation_author") or "",
            "modified": j.get("modified_date") or "", "modified_author": j.get("modified_author") or "", "assigned": j.get("assigned_to") or "", "stage": j.get("stage") or "",
            "description": j.get("description") or "", "due": j.get("due_date") or "", "links": list(j.get("reference_links") or []),
            "snippet": None if not sn else {"type": sn.get("snippet_type") or "", "external": bool(sn.get("is_external")), "reference": sn.get("reference") or "", "schema": sn.get("reference_schema") or ""},
            "docs": [], "related": [], "comments": [], "viewpoints": [], "extra": [], "markup_extra": [], "header_files": [], "frame": "bcf", "model": ""}


def viewpoint_out(vp: dict, snapshot: bytes | None) -> dict:
    out = {"guid": vp["guid"]}
    cam = vp.get("camera")
    if cam and cam.get("position"):
        c = {"camera_view_point": _pt(cam["position"]), "camera_direction": _pt(cam.get("direction") or [0, 1, 0]), "camera_up_vector": _pt(cam.get("up") or [0, 0, 1]),
             "aspect_ratio": float(cam.get("aspect") or 1.0)}
        if cam.get("kind", "perspective") == "perspective":
            c["field_of_view"] = float(cam.get("fov") or 60.0)
            out["perspective_camera"] = c
        else:
            c["view_to_world_scale"] = float(cam.get("scale") or 1.0)
            out["orthogonal_camera"] = c
    if vp.get("lines"):
        out["lines"] = [{"start_point": _pt(a), "end_point": _pt(b)} for a, b in vp["lines"]]
    if vp.get("clipping"):
        out["clipping_planes"] = [{"location": _pt(c["location"]), "direction": _pt(c["direction"])} for c in vp["clipping"]]
    C = vp.get("components") or {"selection": [{"ifc": g} for g in vp.get("selection") or []]}
    comps = {}
    if C.get("selection"):
        comps["selection"] = _comps_out(C["selection"])
    if C.get("coloring"):
        comps["coloring"] = [{"color": g["color"], "components": _comps_out(g["components"])} for g in C["coloring"]]
    if C.get("default_visibility") is not None or C.get("exceptions") or C.get("hints"):
        vis = {"default_visibility": bool(C.get("default_visibility", True) if C.get("default_visibility") is not None else True), "exceptions": _comps_out(C.get("exceptions"))}
        if C.get("hints"):
            h = C["hints"]
            vis["view_setup_hints"] = {"spaces_visible": bool(h.get("spaces")), "space_boundaries_visible": bool(h.get("boundaries")), "openings_visible": bool(h.get("openings"))}
        comps["visibility"] = vis
    if comps:
        out["components"] = comps
    if snapshot:
        out["snapshot"] = {"snapshot_type": "png" if snapshot[:4] == b"\x89PNG" else "jpg", "snapshot_data": base64.b64encode(snapshot).decode()}
    return out


def viewpoint_in(j: dict, sel: dict, col: dict, vis: dict) -> dict:
    cam = None
    if j.get("perspective_camera"):
        p = j["perspective_camera"]
        cam = {"kind": "perspective", "position": _xyz(p.get("camera_view_point")), "direction": _xyz(p.get("camera_direction")), "up": _xyz(p.get("camera_up_vector")), "fov": float(p.get("field_of_view") or 60.0)}
    elif j.get("orthogonal_camera"):
        p = j["orthogonal_camera"]
        cam = {"kind": "orthogonal", "position": _xyz(p.get("camera_view_point")), "direction": _xyz(p.get("camera_direction")), "up": _xyz(p.get("camera_up_vector")), "scale": float(p.get("view_to_world_scale") or 1.0)}
    if cam is not None and (j.get("perspective_camera") or j.get("orthogonal_camera") or {}).get("aspect_ratio"):
        cam["aspect"] = float((j.get("perspective_camera") or j.get("orthogonal_camera"))["aspect_ratio"])
    v = (vis or {}).get("visibility") or {}
    h = v.get("view_setup_hints")
    C = {"selection": _comps((sel or {}).get("selection")), "exceptions": _comps(v.get("exceptions")), "default_visibility": v.get("default_visibility") if v else None,
         "hints": None if not h else {"spaces": bool(h.get("spaces_visible")), "boundaries": bool(h.get("space_boundaries_visible")), "openings": bool(h.get("openings_visible"))},
         "coloring": [{"color": str(g.get("color") or "").upper(), "components": _comps(g.get("components"))} for g in (col or {}).get("coloring") or []], "extra": []}
    return {"guid": BX._g(j.get("guid")), "camera": cam, "components": C, "selection": [c["ifc"] for c in C["selection"] if c.get("ifc")],
            "lines": [[_xyz(l.get("start_point")), _xyz(l.get("end_point"))] for l in j.get("lines") or []],
            "clipping": [{"location": _xyz(c.get("location")), "direction": _xyz(c.get("direction"))} for c in j.get("clipping_planes") or []], "bitmaps": [], "extra": [], "index": str(j.get("index") or "")}


def _hash(t: dict) -> str:
    keep = topic_out(t)
    keep["comments"] = sorted(c.get("guid", "") for c in t.get("comments") or [])
    keep["viewpoints"] = sorted(v.get("guid", "") for v in t.get("viewpoints") or [])
    return hashlib.sha256(json.dumps(keep, sort_keys=True).encode()).hexdigest()[:24]


def pull(b: dict, origin: list, files_dir: str) -> dict:
    s = b.get("server")
    if not s:
        raise ApiError("Connect this project to a BCF server first.", 400)
    tok = _token(s["url"])
    base = "%s/projects/%s" % (s["base"], s["project"])
    mine = {t["guid"]: t for t in b["topics"]}
    added = updated = 0
    conflicts = []
    for j in _req("GET", base + "/topics", tok) or []:
        g = BX._g(j.get("guid"))
        mod = j.get("modified_date") or j.get("creation_date") or ""
        if g in mine and s["server_mod"].get(g) == mod:
            continue
        local = mine.get(g)
        if local is not None and s["seen"].get(g) and _hash(local) != s["seen"][g]:
            conflicts.append({"topic": g, "title": local.get("title")})
            continue
        t = topic_in(j)
        t["comments"] = [{"guid": BX._g(c.get("guid")), "date": c.get("date") or "", "author": c.get("author") or "", "text": c.get("comment") or "", "viewpoint": BX._g(c.get("viewpoint_guid") or ""),
                          "modified": c.get("modified_date") or "", "modified_author": c.get("modified_author") or ""} for c in _req("GET", "%s/topics/%s/comments" % (base, g), tok) or []]
        for vj in _req("GET", "%s/topics/%s/viewpoints" % (base, g), tok) or []:
            vg = vj.get("guid")
            vb = "%s/topics/%s/viewpoints/%s" % (base, g, vg)
            sel = col = vis = None
            for part in ("selection", "coloring", "visibility"):
                try:
                    got = _req("GET", vb + "/" + part, tok)
                except ApiError as err:
                    if err.status != 404:
                        raise
                    got = None
                sel, col, vis = (got, col, vis) if part == "selection" else (sel, got, vis) if part == "coloring" else (sel, col, got)
            vp = viewpoint_in(vj, sel, col, vis)
            if vj.get("snapshot"):
                try:
                    img = _req("GET", vb + "/snapshot", tok, raw=True)
                    name = "snapshot-%s.%s" % (vp["guid"], "png" if img[:4] == b"\x89PNG" else "jpg")
                    folder = os.path.join(files_dir, g)
                    os.makedirs(folder, exist_ok=True)
                    with open(os.path.join(folder, name), "wb") as fh:
                        fh.write(img)
                    vp["snapshot"] = name
                    rel = g + "/" + name
                    if rel not in b.setdefault("files", []):
                        b["files"].append(rel)
                except ApiError:
                    pass
            BX.frame(vp, origin, True)
            t["viewpoints"].append(vp)
        try:
            t["related"] = [BX._g(r.get("related_topic_guid")) for r in _req("GET", "%s/topics/%s/related_topics" % (base, g), tok) or [] if r.get("related_topic_guid")]
        except ApiError:
            pass
        if local is not None:
            t["model"] = local.get("model", "")
            local.clear()
            local.update(t)
            updated += 1
        else:
            b["topics"].append(t)
            mine[g] = t
            added += 1
        s["server_mod"][g] = mod
        s["seen"][g] = _hash(t)
    return {"added": added, "updated": updated, "conflicts": conflicts}


def push(b: dict, origin: list, files_dir: str) -> dict:
    s = b.get("server")
    if not s:
        raise ApiError("Connect this project to a BCF server first.", 400)
    tok = _token(s["url"])
    base = "%s/projects/%s" % (s["base"], s["project"])
    sent = {"topics": 0, "comments": 0, "viewpoints": 0}
    for t in b["topics"]:
        g = t["guid"]
        h = _hash(t)
        if s["seen"].get(g) == h:
            continue
        known = g in s["server_mod"]
        got = _req("PUT" if known else "POST", base + ("/topics/%s" % g if known else "/topics"), tok, topic_out(t))
        sent["topics"] += 1
        have_c = {BX._g(c.get("guid")) for c in (_req("GET", "%s/topics/%s/comments" % (base, g), tok) or [])} if known else set()
        have_v = {BX._g(v.get("guid")) for v in (_req("GET", "%s/topics/%s/viewpoints" % (base, g), tok) or [])} if known else set()
        for vp in t.get("viewpoints") or []:
            if vp.get("guid") in have_v:
                continue
            w = copy.deepcopy(vp)
            BX.frame(w, origin, False)
            snap = None
            if vp.get("snapshot"):
                path = os.path.join(files_dir, t.get("folder") or g, os.path.basename(vp["snapshot"]))
                if os.path.isfile(path):
                    with open(path, "rb") as fh:
                        snap = fh.read()
            _req("POST", "%s/topics/%s/viewpoints" % (base, g), tok, viewpoint_out(w, snap))
            sent["viewpoints"] += 1
        for c in t.get("comments") or []:
            if c.get("guid") in have_c:
                continue
            body = {"guid": c.get("guid") or str(uuid.uuid4()), "comment": c.get("text") or ""}
            if c.get("viewpoint"):
                body["viewpoint_guid"] = c["viewpoint"]
            _req("POST", "%s/topics/%s/comments" % (base, g), tok, body)
            sent["comments"] += 1
        if t.get("related"):
            try:
                _req("PUT", "%s/topics/%s/related_topics" % (base, g), tok, [{"related_topic_guid": r} for r in t["related"]])
            except ApiError:
                pass
        s["server_mod"][g] = (got or {}).get("modified_date") or (got or {}).get("creation_date") or s["server_mod"].get(g, "")
        if got and got.get("server_assigned_id"):
            t["server_id"] = str(got["server_assigned_id"])
        s["seen"][g] = _hash(t)
    return sent
