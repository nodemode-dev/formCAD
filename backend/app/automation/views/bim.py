from app.automation import ops
from app.automation.ops import OpError
from app.automation.views import local, names


def _doc(a) -> object:
    doc = ops.document(str(a.get("document") or ""))
    if doc.kind != "bim":
        raise OpError("This document is a %s; the BIM tools work on a BIM project. Create one with formcad_new_document template 'bim'." % doc.kind)
    return doc


SITE_ROUTES = ("list", "cloud", "surface", "surface_edit", "alignment", "profile", "corridor", "corridor_regions", "sections", "mass_haul", "design_check", "equations", "offset", "pad", "pad_balance", "volume", "grading", "grading_volume", "grading_balance",
               "grading_paste", "points", "structure", "catchment", "pipe", "check", "network_design", "rain", "route", "show", "landxml_import", "landxml_export", "ifc_export", "remove")


def site_operations() -> list:
    from app.routers import civil

    return list(dict.fromkeys([*SITE_ROUTES, *civil.READS, *civil.EDITS, *civil.SHEETS]))


def _path(doc, tail: str) -> str:
    return "/api/docs/%s/bim%s" % (doc.id, tail)


def tools() -> list:
    from app.automation.mcp import DOC, _ann, _obj, _result

    model = {"type": "string", "description": "A model id of the project, such as M1, as bim_query lists them."}

    def t_open(a):
        doc = _doc(a)
        return _result(local.json_of("POST", _path(doc, "/models"), body={"path": str(a.get("path") or ""), "name": str(a.get("name") or "")}))

    def t_query(a):
        doc = _doc(a)
        what = str(a.get("what") or "summary")
        if what == "summary":
            return _result(local.json_of("GET", _path(doc, "")))
        mid = str(a.get("model") or "")
        if not mid:
            raise OpError("Name the model.")
        if what == "tree":
            return _result(local.json_of("GET", _path(doc, "/models/%s/tree" % mid)))
        if what == "props":
            return _result(local.json_of("POST", _path(doc, "/models/%s/props" % mid), body={"ids": list(a.get("ids") or [])[:50]}))
        if what == "georef":
            return _result(local.json_of("GET", _path(doc, "/models/%s/georef" % mid)))
        raise OpError("what is summary, tree, props or georef.")

    def t_set(a):
        doc = _doc(a)
        mid = str(a.get("model") or "")
        body = {k: a[k] for k in ("op", "guid", "id", "pset", "values", "name", "value", "guids") if k in a}
        return _result(local.json_of("POST", _path(doc, "/models/%s/edit" % mid), body=body))

    def t_save(a):
        doc = _doc(a)
        return _result(local.json_of("POST", _path(doc, "/models/%s/save" % str(a.get("model") or "")), body={"path": str(a.get("path") or "")}))

    def t_ids(a):
        doc = _doc(a)
        return _result(local.json_of("POST", _path(doc, "/ids/check"), body={"ids_path": str(a.get("ids_path") or ""), "models": list(a.get("models") or []), "bcf_out": str(a.get("bcf_out") or "")}))

    def t_bcf_list(a):
        doc = _doc(a)
        s = local.json_of("GET", _path(doc, ""))
        b = s.get("bcf") or {"topics": []}
        status = a.get("status")
        topics = [t for t in b.get("topics", []) if not status or t.get("status") == status]
        return _result({"path": b.get("path"), "topics": [{k: t.get(k) for k in ("guid", "title", "status", "type", "author", "created", "model")} | {"comments": len(t.get("comments") or [])} for t in topics]})

    def t_bcf_add(a):
        doc = _doc(a)
        body = {k: a[k] for k in ("title", "description", "type", "status", "model", "selection", "comment", "priority", "labels", "due", "assigned", "stage", "links", "hidden", "colours", "clipping") if k in a}
        return _result(local.json_of("POST", _path(doc, "/bcf/topics"), body=body))

    def t_structure(a):
        doc = _doc(a)
        what = str(a.get("what") or "list")
        vals = names.values(a)
        base = "/api/docs/%s/structure" % doc.id
        if what == "list":
            return _result(local.json_of("GET", base))
        if what == "model":
            return _result(local.json_of("GET", base + "/model"))
        if what == "settings":
            return _result(local.json_of("PUT", base + "/settings", body=vals))
        if what == "case":
            return _result(local.json_of("POST", base + "/cases", body=vals))
        if what == "combo":
            return _result(local.json_of("POST", base + "/combos", body=vals))
        if what == "standard_combos":
            return _result(local.json_of("POST", base + "/combos/standard"))
        if what in ("drop_case", "drop_combo"):
            return _result(local.json_of("DELETE", base + "/%s/%s" % ("cases" if what == "drop_case" else "combos", str(vals.get("id") or ""))))
        if what == "solve":
            body = {k: vals[k] for k in ("analysis", "modes", "case", "segments", "torsion") if k in vals}
            return _result(local.json_of("POST", base + "/solve", body=body) if body else local.json_of("POST", base + "/solve"))
        if what == "buckling":
            got = local.json_of("GET", base)
            if not got.get("buckling"):
                raise OpError("No buckling analysis yet: solve with values {analysis: buckling}.")
            return _result(got["buckling"])
        if what == "results":
            return _result(local.json_of("GET", base + "/results/%s?sort=%s&limit=%d" % (str(vals.get("id") or ""), str(vals.get("sort") or "ratio"), int(vals.get("limit") or 50))))
        if what == "member":
            return _result(local.json_of("GET", base + "/members/%s?case=%s" % (str(vals.get("id") or ""), str(vals.get("case") or ""))))
        if what == "design":
            return _result(local.json_of("GET", base + "/design/%s?limit=%d" % (str(vals.get("id") or ""), int(vals.get("limit") or 50))))
        if what == "design_settings":
            return _result(local.json_of("PUT", base + "/design", body={"members": vals.get("members") or {}, "replace": bool(vals.get("replace"))}))
        raise OpError("what is list, model, settings, case, combo, standard_combos, drop_case, drop_combo, solve, buckling, results, member, design or design_settings.")

    def t_bcf_edit(a):
        doc = _doc(a)
        what = str(a.get("what") or "")
        vals = names.values(a)
        g = str(vals.pop("guid", "") or "")
        if what == "edit":
            return _result(local.json_of("PATCH", _path(doc, "/bcf/topics/%s" % g), body=vals))
        if what == "viewpoint":
            return _result(local.json_of("POST", _path(doc, "/bcf/topics/%s/viewpoints" % g), body=vals))
        if what == "delete":
            return _result(local.json_of("DELETE", _path(doc, "/bcf/topics/%s" % g)))
        if what in ("open", "save"):
            return _result(local.json_of("POST", _path(doc, "/bcf/%s" % what), body={"path": str(vals.get("path") or ""), "version": str(vals.get("version") or "3.0")}))
        if what == "server_projects":
            return _result(local.json_of("POST", "/api/bim/bcf/server/projects", body={"url": str(vals.get("url") or ""), "token": str(vals.get("token") or "")}))
        if what == "server_connect":
            return _result(local.json_of("POST", _path(doc, "/bcf/server/connect"), body={"url": str(vals.get("url") or ""), "project": str(vals.get("project") or ""), "token": str(vals.get("token") or "")}))
        if what in ("pull", "push", "disconnect"):
            return _result(local.json_of("POST", _path(doc, "/bcf/server/%s" % what)))
        raise OpError("what is edit, viewpoint, delete, open, save, server_projects, server_connect, pull, push or disconnect.")

    def t_build(a):
        doc = _doc(a)
        what = str(a.get("what") or "")
        tail = {"storey": "storeys", "grid": "grids", "element": "elements", "elements": "elements/batch", "spaces": "spaces", "mass": "mass", "option": "options",
                "free_grid": "grids/free", "grid_bind": "grids/bind", "storey_insert": "storeys/insert", "copy_to_storeys": "copy-to-storeys", "pushpull": "pushpull",
                "from_walls": "from-walls", "follow_walls": "edges", "wall_split": "walls/split", "wall_trim": "walls/trim", "wall_turn": "walls/turn"}.get(what)
        if what == "wall_length":
            vals = names.values(a)
            return _result(local.json_of("POST", "/api/docs/%s/building/walls/%s/length" % (doc.id, str(vals.pop("wall", ""))), body=vals))
        if what == "mass_to_building":
            return _result(local.json_of("POST", "/api/docs/%s/building/mass/%s/convert" % (doc.id, str(a.get("mass") or "")), body=dict(a.get("values") or {})))
        if what == "grid_move":
            vals = names.values(a)
            return _result(local.json_of("POST", "/api/docs/%s/building/grids/%s/move" % (doc.id, str(vals.pop("grid", ""))), body=vals))
        if what == "adopt_ifc":
            return _result(local.json_of("POST", "/api/docs/%s/bim/models/%s/to-building" % (doc.id, str((a.get("values") or {}).get("model") or ""))))
        if not tail:
            raise OpError("what is storey, grid, free_grid, grid_move, grid_bind, storey_insert, copy_to_storeys, pushpull, from_walls, follow_walls, wall_split, wall_trim, wall_turn, wall_length, adopt_ifc, element, elements, spaces, mass, mass_to_building or option.")
        return _result(local.json_of("POST", "/api/docs/%s/building/%s" % (doc.id, tail), body=dict(a.get("values") or {})))

    def t_building(a):
        doc = _doc(a)
        what = str(a.get("what") or "summary")
        path = {"summary": "", "check": "/check", "objects": "/objects"}.get(what)
        if path is None:
            raise OpError("what is summary, check or objects.")
        return _result(local.json_of("GET", "/api/docs/%s/building%s" % (doc.id, path)))

    def t_bexport(a):
        doc = _doc(a)
        return _result(local.json_of("POST", "/api/docs/%s/building/export" % doc.id, body={"path": str(a.get("path") or ""), "schema_name": str(a.get("schema") or "IFC4"), "mvd": str(a.get("mvd") or "reference"), "mapping": str(a.get("mapping") or "")}))

    def t_sheets(a):
        doc = _doc(a)
        what = str(a.get("what") or "list")
        base = "/api/docs/%s/sheets" % doc.id
        vals = names.values(a)
        if what == "list":
            return _result(local.json_of("GET", base))
        if what == "make_set":
            return _result(local.json_of("POST", base + "/auto", body={"paper": str(vals.get("paper") or "A1"), "replace": bool(vals.get("replace", False))}))
        if what == "view":
            return _result(local.json_of("POST", base + "/views", body=vals))
        if what == "sheet":
            return _result(local.json_of("POST", base + "/sheets", body=vals))
        if what == "place":
            return _result(local.json_of("POST", base + "/sheets/%s/place" % str(vals.get("sheet") or ""), body={"view": str(vals.get("view") or ""), "at": vals.get("at")}))
        if what == "rules":
            return _result(local.json_of("PUT", base + "/rules", body={"rules": list(vals.get("rules") or [])}))
        if what == "titles":
            return _result(local.json_of("PUT", base + "/titles", body=vals))
        view = base + "/views/%s" % str(vals.pop("view", "") or "")
        if what == "view_edit":
            return _result(local.json_of("PATCH", view, body=vals))
        if what == "snap":
            return _result(local.json_of("POST", view + "/snap", body=vals))
        if what == "note":
            nid = str(vals.pop("note", "") or "")
            return _result(local.json_of("PATCH" if nid else "POST", view + "/notes" + ("/" + nid if nid else ""), body=vals))
        if what == "note_remove":
            return _result(local.json_of("DELETE", view + "/notes/%s" % str(vals.get("note") or "")))
        if what == "tag_all":
            return _result(local.json_of("POST", view + "/tags", body=vals))
        if what == "callout":
            return _result(local.json_of("POST", view + "/callout", body=vals))
        if what == "template":
            tid = str(vals.pop("template", "") or "")
            return _result(local.json_of("PATCH" if tid else "POST", base + "/templates" + ("/" + tid if tid else ""), body=vals))
        if what == "keynotes":
            return _result(local.json_of("PUT", base + "/keynotes", body=vals))
        raise OpError("what is list, make_set, view, sheet, place, rules, titles, view_edit, snap, note, note_remove, tag_all, callout, template or keynotes.")

    def t_coord(a):
        doc = _doc(a)
        what = str(a.get("what") or "")
        vals = names.values(a)
        base = "/api/docs/%s/bim/" % doc.id
        if what == "clash":
            return _result(local.json_of("POST", base + "clash", body=vals))
        if what == "checks":
            return _result(local.json_of("POST", base + "checks", body={"model": str(vals.get("model") or "")}))
        if what == "compare":
            return _result(local.json_of("POST", base + "compare", body={"model": str(vals.get("model") or ""), "path": str(vals.get("path") or "")}))
        if what == "state":
            return _result(local.json_of("GET", base + "state"))
        sid = str(vals.get("set") or "")
        if what == "set_save":
            return _result(local.json_of("POST", base + "clash/sets", body=vals))
        if what == "sets":
            return _result(local.json_of("GET", base + "clash/sets"))
        if what == "set_run":
            return _result(local.json_of("POST", base + "clash/sets/%s/run" % sid))
        if what == "set_items":
            return _result(local.json_of("GET", base + "clash/sets/%s/items?status=%s" % (sid, str(vals.get("status") or ""))))
        if what == "set_item":
            return _result(local.json_of("PATCH", base + "clash/sets/%s/items/%s" % (sid, str(vals.get("key") or "")), body={k: vals[k] for k in ("status", "assignee", "note") if k in vals}))
        if what == "set_delete":
            return _result(local.json_of("DELETE", base + "clash/sets/%s" % sid))
        raise OpError("what is clash, checks, compare, state, sets, set_save, set_run, set_items, set_item or set_delete.")

    def t_find(a):
        doc = _doc(a)
        return _result(local.json_of("POST", "/api/docs/%s/building/find" % doc.id, body={"text": str(a.get("text") or "")}))

    def t_data(a):
        doc = _doc(a)
        what = str(a.get("what") or "")
        vals = names.values(a)
        base = "/api/docs/%s/building/" % doc.id
        kind = str(vals.get("kind") or "door")
        if what == "schedule":
            return _result(local.json_of("GET", base + "schedules/" + kind))
        if what == "edit_cell":
            return _result(local.json_of("PATCH", base + "schedules/" + kind, body={"id": str(vals.get("id") or ""), "key": str(vals.get("key") or ""), "value": vals.get("value")}))
        if what == "export":
            return _result(local.json_of("POST", base + "schedules/%s/export" % kind, body={"path": str(vals.get("path") or "")}))
        if what == "expression":
            return _result(local.json_of("POST", base + "expressions", body={"id": str(vals.get("id") or ""), "name": str(vals.get("name") or ""), "formula": str(vals.get("formula") or "")}))
        if what == "value":
            return _result(local.json_of("POST", base + "values", body={"id": str(vals.get("id") or ""), "prop": str(vals.get("prop") or ""), "value": vals.get("value"), "source": "agent"}))
        if what == "history":
            return _result(local.json_of("GET", base + "elements/%s/history" % str(vals.get("id") or "")))
        if what == "apply_attributes":
            return _result(local.json_of("POST", base + "attributes/apply"))
        if what == "cobie":
            return _result(local.json_of("POST", base + "cobie", body={"path": str(vals.get("path") or "")}))
        sid = str(vals.get("id") or vals.get("schedule") or "")
        if what == "designer_list":
            return _result(local.json_of("GET", base + "designer"))
        if what == "designer_save":
            return _result(local.json_of("POST", base + "designer", body=vals))
        if what == "designer_preview":
            return _result(local.json_of("POST", base + "designer/preview", body=vals))
        if what == "designer_show":
            return _result(local.json_of("GET", base + "designer/" + sid))
        if what == "designer_edit":
            return _result(local.json_of("PATCH", base + "designer/" + sid, body={"id": str(vals.get("element") or ""), "key": str(vals.get("key") or ""), "value": vals.get("value")}))
        if what == "designer_export":
            return _result(local.json_of("POST", base + "designer/%s/export" % sid, body={"path": str(vals.get("path") or "")}))
        if what == "designer_delete":
            return _result(local.json_of("DELETE", base + "designer/" + sid))
        raise OpError("what is schedule, edit_cell, export, expression, value, history, apply_attributes, cobie, designer_list, designer_save, designer_preview, designer_show, designer_edit, designer_export or designer_delete.")

    def t_review(a):
        doc = _doc(a)
        what = str(a.get("what") or "list")
        vals = names.values(a)
        base = "/api/docs/%s/review" % doc.id
        if what == "list":
            return _result(local.json_of("GET", base))
        if what == "add_set":
            return _result(local.json_of("POST", base + "/sets", body={"path": str(vals.get("path") or ""), "name": str(vals.get("name") or "")}))
        if what == "find_sheet":
            return _result(local.json_of("GET", base + "/sets/%s/find?label=%s" % (str(vals.get("set") or ""), str(vals.get("label") or ""))))
        if what == "calibrate":
            return _result(local.json_of("POST", base + "/sets/%s/pages/%d/calibrate" % (str(vals.get("set") or ""), int(vals.get("page") or 1)), body=vals))
        if what == "mark":
            return _result(local.json_of("POST", base + "/marks", body=vals))
        if what == "punch":
            return _result(local.json_of("POST", base + "/punch", body=vals))
        if what == "punch_edit":
            return _result(local.json_of("PATCH", base + "/punch/%s" % str(vals.get("id") or ""), body=vals))
        pick = {"path": str(vals.get("path") or ""), "filter": dict(vals.get("filter") or {}), "view": str(vals.get("view") or ""), "version": str(vals.get("version") or "3.0"), "title": str(vals.get("title") or "")}
        if what == "punch_export":
            return _result(local.json_of("POST", base + "/punch/export", body=pick))
        if what == "punch_bcf":
            return _result(local.json_of("POST", base + "/punch/bcf", body=pick))
        if what == "punch_list":
            from urllib.parse import urlencode

            return _result(local.json_of("GET", base + "/punch?" + urlencode({k: str(v) for k, v in vals.items() if k in ("status", "priority", "assignee", "trade", "set", "due_before", "text", "view")})))
        if what == "punch_view":
            return _result(local.json_of("PUT", base + "/punch/views/%s" % str(vals.get("name") or ""), body=dict(vals.get("filter") or {})))
        if what == "punch_issues":
            return _result(local.json_of("POST", base + "/punch/issues", body={"filter": dict(vals.get("filter") or {}), "view": str(vals.get("view") or "")}))
        if what == "mark_edit":
            return _result(local.json_of("PATCH", base + "/marks/%s" % str(vals.get("id") or ""), body=vals))
        if what == "marks":
            from urllib.parse import urlencode

            return _result(local.json_of("GET", base + "/marks?" + urlencode({k: str(v) for k, v in vals.items() if k in ("set", "page", "kind", "status", "author", "text")})))
        if what == "relink":
            return _result(local.json_of("POST", base + "/sets/%s/relink" % str(vals.get("set") or ""), body={"path": str(vals.get("path") or "")}))
        if what in ("send_file", "fetch_file"):
            return _result(local.json_of("POST", base + "/sets/%s/%s" % (str(vals.get("set") or ""), what[:-5])))
        if what == "toolset":
            return _result(local.json_of("POST", "/api/review/toolsets/%s" % str(vals.get("action") or ""), body={"name": str(vals.get("name") or ""), "path": str(vals.get("path") or ""), "library": str(vals.get("library") or "")}))
        if what == "compare":
            return _result(local.json_of("POST", base + "/compare", body=vals))
        sid, pn = str(vals.get("set") or ""), int(vals.get("page") or 1)
        if what == "index":
            return _result(local.json_of("POST", base + "/sets/%s/index" % sid))
        if what == "text":
            return _result(local.json_of("GET", base + "/sets/%s/pages/%d/text" % (sid, pn)))
        if what == "search":
            from urllib.parse import urlencode

            return _result(local.json_of("GET", base + "/search?" + urlencode({"q": str(vals.get("q") or ""), "sets": ",".join(vals.get("sets") or [])})))
        if what == "binder":
            return _result(local.json_of("POST", base + "/binders", body=vals))
        if what == "scale_region":
            return _result(local.json_of("POST", base + "/sets/%s/pages/%d/scale-region" % (sid, pn), body=vals))
        if what == "verify_scale":
            return _result(local.json_of("POST", base + "/sets/%s/pages/%d/verify-scale" % (sid, pn), body=vals))
        if what == "annotated":
            return _result(local.json_of("POST", base + "/sets/%s/annotated" % sid, body={"path": str(vals.get("path") or ""), "flatten": bool(vals.get("flatten"))}))
        if what == "marks_export":
            return _result(local.json_of("POST", base + "/marks/export", body={"path": str(vals.get("path") or ""), "filter": dict(vals.get("filter") or {}), "title": str(vals.get("title") or "")}))
        if what in ("sync", "arrange", "split"):
            return _result(local.json_of("POST", base + "/sets/%s/%s" % (sid, what), body={k: v for k, v in vals.items() if k != "set"}))
        if what == "combine":
            return _result(local.json_of("POST", base + "/combine", body=vals))
        raise OpError("what is list, add_set, find_sheet, relink, send_file, fetch_file, index, text, search, binder, calibrate, scale_region, verify_scale, mark, mark_edit, marks, marks_export, annotated, sync, arrange, combine, split, toolset, punch, punch_edit, punch_list, punch_view, punch_export, punch_bcf, punch_issues or compare.")

    def t_takeoff(a):
        doc = _doc(a)
        what = str(a.get("what") or "list")
        vals = names.values(a)
        base = "/api/docs/%s/review/takeoff" % doc.id
        if what == "list":
            return _result(local.json_of("GET", "/api/docs/%s/review" % doc.id)["takeoff"])
        if what == "item":
            return _result(local.json_of("POST", base + "/items", body=vals))
        if what == "edit":
            return _result(local.json_of("PATCH", base + "/items/%s" % str(vals.get("id") or ""), body=vals))
        if what == "count":
            return _result(local.json_of("POST", base + "/count", body=vals))
        if what == "model":
            return _result(local.json_of("POST", base + "/model"))
        if what == "export":
            return _result(local.json_of("POST", base + "/export", body={"path": str(vals.get("path") or "")}))
        if what == "bid":
            given = "&".join("%s=%s" % (k, float(vals[k])) for k in ("overhead", "profit", "tax") if vals.get(k) is not None)
            if vals.get("save"):
                return _result(local.json_of("PUT", base + "/bid", body={k: v for k, v in vals.items() if k != "save"}))
            return _result(local.json_of("GET", base + "/bid" + ("?" + given if given else "")))
        if what == "find":
            return _result(local.json_of("POST", base + "/find", body=vals))
        if what == "recipes":
            return _result(local.json_of("GET", "/api/review/takeoff/recipes"))
        if what == "recipe_save":
            return _result(local.json_of("PUT", "/api/review/takeoff/recipes", body=vals))
        if what == "revision_pairs":
            from urllib.parse import urlencode

            return _result(local.json_of("GET", base + "/revision/pairs?" + urlencode({k: str(vals.get(k) or "") for k in ("a_set", "b_set")})))
        if what == "revision":
            return _result(local.json_of("POST", base + "/revision", body=vals))
        if what == "revision_carry":
            return _result(local.json_of("POST", base + "/revision/carry", body=vals))
        raise OpError("what is list, item, edit, find, count, recipes, recipe_save, model, export, bid, revision_pairs, revision or revision_carry.")

    def t_steel(a):
        doc = _doc(a)
        what = str(a.get("what") or "")
        vals = names.values(a)
        base = "/api/docs/%s/building/steel/" % doc.id
        from app.building import steelnames

        try:
            if what != "connection":
                steelnames.check(what, vals)
        except ValueError as err:
            raise OpError("%s Nothing was changed." % err)
        if what == "profiles":
            return _result(local.json_of("GET", "/api/steel/profiles"))
        if what == "connection":
            return _result(local.json_of("POST", base + "connections", body=vals))
        if what == "rule":
            return _result(local.json_of("POST", base + "rule", body=vals))
        if what == "mesh":
            return _result(local.json_of("POST", base + "mesh", body=vals))
        if what == "schedule":
            from urllib.parse import urlencode

            return _result(local.json_of("GET", base + "schedule" + ("?" + urlencode({"table": vals["table"]}) if vals.get("table") else "")))
        if what == "schedule_export":
            return _result(local.json_of("POST", base + "schedule/export", body={"path": str(vals.get("path") or ""), "table": str(vals.get("table") or "")}))
        if what == "shape_tables":
            return _result(local.json_of("GET", "/api/rebar/shape-tables"))
        if what == "shape_codes":
            return _result(local.json_of("POST", base + "shape-codes", body={"table": str(vals.get("table") or "")}))
        if what == "shape_import":
            return _result(local.json_of("POST", "/api/rebar/shape-tables/import", body={"path": str(vals.get("path") or "")}))
        if what == "nc1":
            return _result(local.json_of("POST", base + "nc1", body={"folder": str(vals.get("folder") or ""), "ids": [str(x) for x in vals.get("ids") or []]}))
        if what == "sequence":
            return _result(local.json_of("POST", base + "sequence"))
        if what == "analytical":
            return _result(local.json_of("GET", base + "analytical"))
        if what == "autopilot":
            return _result(local.json_of("POST", base + "autopilot", body={"rules": vals}))
        if what == "checks":
            return _result(local.json_of("GET", base + "checks"))
        if what == "parts":
            return _result(local.json_of("GET", base + "connections/%s" % str(vals.get("id") or "")))
        if what == "cuts":
            return _result(local.json_of("POST", base + "cuts", body=vals))
        if what == "nc1_view":
            if not any(vals.get(k) for k in ("path", "id", "piece")):
                raise OpError("Say which piece: id, a member; piece, a mark; or path, an NC1 file.")
            return _result(local.json_of("POST", base + "nc1/view", body={k: str(vals.get(k) or "") for k in ("path", "id", "piece")}))
        if what == "plates_dxf":
            return _result(local.json_of("POST", base + "plates/dxf", body={"folder": str(vals.get("folder") or ""), "ids": [str(x) for x in vals.get("ids") or []]}))
        if what == "rebar_place":
            return _result(local.json_of("POST", base + "rebar/place", body=vals))
        if what == "rebar_drag":
            return _result(local.json_of("POST", base + "rebar/sets/%s/drag" % str(vals.get("set") or ""), body={k: v for k, v in vals.items() if k != "set"}))
        if what == "rebar_change":
            return _result(local.json_of("PATCH", base + "rebar/sets/%s" % str(vals.get("set") or ""), body={k: v for k, v in vals.items() if k != "set"}))
        if what == "rebar_drawing":
            return _result(local.json_of("POST", base + "rebar/drawing", body=vals))
        if what == "rebar_design":
            return _result(local.json_of("POST", base + "rebar/design", body=vals))
        if what == "rebar_cut_openings":
            return _result(local.json_of("POST", base + "rebar/cut-openings"))
        if what == "rebar_marks":
            return _result(local.json_of("POST", base + "rebar/marks", body={"prefix": str(vals.get("prefix") or "")}))
        if what == "rebar_rules":
            return _result(local.json_of("PUT", base + "rebar/rules", body=vals) if vals else local.json_of("GET", base + "rebar/rules"))
        if what == "rebar_checks":
            return _result(local.json_of("GET", base + "rebar/checks"))
        if what == "strength":
            return _result(local.json_of("GET", base + "strength"))
        if what == "factor_sets":
            return _result(local.json_of("GET", "/api/steel/connection-factors"))
        if what == "factor_save":
            return _result(local.json_of("PUT", "/api/steel/connection-factors", body={"name": str(vals.get("name") or ""), "values": vals.get("values") or {}}))
        if what == "factors":
            return _result(local.json_of("POST", base + "factors", body={"name": str(vals.get("name") or ""), **({"values": vals["values"]} if vals.get("values") else {})}))
        if what == "fabrication":
            return _result(local.json_of("POST", base + "fabrication", body=vals) if vals else local.json_of("GET", base + "fabrication"))
        if what == "lists":
            return _result(local.json_of("POST", base + "lists/export", body=vals) if vals.get("path") else local.json_of("GET", base + "lists"))
        if what == "part_sheets":
            return _result(local.json_of("POST", base + "part-sheets", body=vals))
        if what == "assembly":
            return _result(local.json_of("POST", base + "assemblies", body=vals))
        if what == "assembly_remove":
            from urllib.parse import quote

            return _result(local.json_of("DELETE", base + "assemblies/" + quote(str(vals.get("mark") or "-"), safe="")))
        if what == "marks":
            return _result(local.json_of("GET", base + "marks"))
        if what == "number":
            return _result(local.json_of("POST", base + "marks", body=vals))
        if what == "cut_list":
            return _result(local.json_of("POST", base + "cut-list", body={k: vals[k] for k in ("stock", "saw") if k in vals}))
        if what == "rebar_follow":
            return _result(local.json_of("POST", base + "rebar/follow"))
        raise OpError("what is marks, number, cut_list, rebar_follow, profiles, connection, rule, mesh, schedule, schedule_export, shape_tables, shape_codes, shape_import, nc1, sequence, analytical, autopilot, checks, parts, cuts, nc1_view, plates_dxf, strength, factor_sets, factor_save, factors, fabrication, lists, part_sheets, assembly, assembly_remove, rebar_place, rebar_marks, rebar_rules, rebar_checks, rebar_cut_openings, rebar_design, rebar_change, rebar_drag or rebar_drawing.")

    def t_site(a):
        doc = _doc(a)
        what = str(a.get("what") or "")
        vals = names.values(a)
        base = "/api/docs/%s/site" % doc.id
        posts = {"cloud": "/clouds", "surface": "/surfaces", "alignment": "/alignments", "corridor": "/corridors", "pad": "/pads", "structure": "/structures", "pipe": "/pipes",
                 "rain": "/rain", "route": "/routes", "show": "/show", "landxml_import": "/landxml/import", "landxml_export": "/landxml/export", "ifc_export": "/ifc"}
        if what == "list":
            return _result(local.json_of("GET", base))
        if what in posts:
            return _result(local.json_of("POST", base + posts[what], body=vals))
        if what == "volume":
            return _result(local.json_of("GET", base + "/pads/%s/volume" % str(vals.get("id") or "")))
        if what == "profile":
            return _result(local.json_of("GET", base + "/alignments/%s?step=%s" % (str(vals.get("id") or ""), float(vals.get("step") or 5000))))
        if what == "check":
            return _result(local.json_of("GET", base + "/network/check?min_slope=%s&min_cover=%s" % (float(vals.get("min_slope", 0.5)), float(vals.get("min_cover", 900)))))
        aid = str(vals.pop("alignment_id", vals.get("id") or ""))
        roads = {"design_check": "/alignments/%s/check" % aid, "equations": "/alignments/%s/equations" % aid, "offset": "/alignments/%s/offset" % aid,
                 "corridor_regions": "/corridors/regions", "catchment": "/structures/%s/catchment" % str(vals.get("structure") or ""), "network_design": "/network/design"}
        if what in roads:
            return _result(local.json_of("POST", base + roads[what], body=vals))
        if what == "sections":
            return _result(local.json_of("GET", base + "/corridors/%s/sections" % str(vals.get("id") or "")))
        oid = str(vals.get("id") or "")
        terrain = {"surface_edit": "/surfaces/%s/edit" % oid, "grading": "/gradings", "grading_balance": "/gradings/%s/balance" % oid, "grading_paste": "/gradings/%s/paste" % oid,
                   "pad_balance": "/pads/%s/balance" % oid, "points": "/points"}
        if what in terrain:
            return _result(local.json_of("POST", base + terrain[what], body=vals))
        if what == "grading_volume":
            return _result(local.json_of("GET", base + "/gradings/%s/volume" % oid))
        if what == "mass_haul":
            return _result(local.json_of("GET", base + "/corridors/%s/masshaul?shrink=%s" % (oid, float(vals.get("shrink", 0.9)))))
        if what == "remove":
            return _result(local.json_of("DELETE", base + "/%s/%s" % (str(vals.get("kind") or ""), oid)))
        from app.routers import civil

        if what in civil.READS or what in civil.EDITS or what in civil.SHEETS:
            return _result(local.json_of("POST", base + "/do/" + what, body=vals))
        raise OpError("what is one of %s." % ", ".join(site_operations()))

    def t_concept(a):
        doc = _doc(a)
        what = str(a.get("what") or "")
        vals = names.values(a)
        base = "/api/docs/%s/concept" % doc.id
        posts = {"pushpull": "/pushpull", "make_building": "/make-building", "sun": "/sun", "study": "/sun/study", "style": "/style", "scene": "/scenes",
                 "entourage": "/entourage", "guide": "/guides", "sketch": "/sketch", "material": "/materials", "dae": "/dae"}
        if what == "list":
            return _result(local.json_of("GET", base))
        if what == "faces":
            return _result(local.json_of("GET", base + "/masses/%s/faces" % str(vals.get("mass") or "")))
        if what in posts:
            return _result(local.json_of("POST", base + posts[what], body=vals))
        raise OpError("what is list, faces, pushpull, make_building, sun, study, style, scene, entourage, guide, sketch, material or dae.")

    def t_systems(a):
        doc = _doc(a)
        what = str(a.get("what") or "")
        vals = names.values(a)
        base = "/api/docs/%s/systems" % doc.id
        if what == "list":
            return _result(local.json_of("GET", base))
        if what in ("system", "run", "equipment"):
            return _result(local.json_of("POST", base + {"system": "/systems", "run": "/runs", "equipment": "/equipment"}[what], body=vals))
        if what == "size":
            return _result(local.json_of("POST", base + "/runs/%s/size" % str(vals.get("id") or ""), body=vals))
        if what == "calc":
            return _result(local.json_of("POST", "/api/systems/size", body=vals))
        if what == "ifc":
            return _result(local.json_of("POST", base + "/ifc", body=vals))
        raise OpError("what is list, system, run, equipment, size, calc or ifc.")

    def t_perform(a):
        doc = _doc(a)
        what = str(a.get("what") or "")
        vals = names.values(a)
        base = "/api/docs/%s/perform" % doc.id
        if what == "list":
            return _result(local.json_of("GET", base))
        if what == "quantities":
            return _result(local.json_of("GET", base + "/quantities"))
        if what == "materials":
            return _result(local.json_of("GET", base + "/materials"))
        if what == "map":
            return _result(local.json_of("POST", base + "/materials", body=vals))
        if what == "factors":
            from urllib.parse import urlencode

            return _result(local.json_of("GET", "/api/lca/search?" + urlencode({k: vals[k] for k in ("q", "source", "unit", "limit") if k in vals})))
        if what == "import":
            return _result(local.json_of("POST", "/api/lca/import", body=vals))
        if what in ("settings", "gbxml", "energy", "lifecycle"):
            return _result(local.json_of("POST", base + "/" + what, body=vals))
        raise OpError("what is list, settings, gbxml, energy, lifecycle, quantities, materials, map, factors or import.")

    def t_publish(a):
        doc = _doc(a)
        return _result(local.json_of("POST", "/api/docs/%s/sheets/publish" % doc.id, body={"format": str(a.get("format") or "pdf"), "path": str(a.get("path") or ""), "sheets": [str(s) for s in a.get("sheets") or []]}))

    edit_schema = _obj({
        "model": model,
        "op": {"type": "string", "enum": ["pset", "attr", "delete"]},
        "guid": {"type": "string", "description": "The element's GlobalId."},
        "pset": {"type": "string"},
        "values": {"type": "object", "description": "Property name to value; null removes the property."},
        "name": {"type": "string", "enum": ["Name", "Description", "ObjectType", "Tag", "LongName"]},
        "value": {"type": ["string", "null"]},
        "guids": {"type": "array", "items": {"type": "string"}},
        "document": DOC,
    }, ["model", "op"])
    return [
        ("bim_open", "Federate an IFC file (.ifc, .ifczip or .ifcxml) into the active BIM project. The file must lie in a granted folder. Returns {model:{id,name,path}, summary:{schema,counts,storeys}, geometry:{elements,triangles,bbox}}. Example: {path:'/work/arch.ifc'}.",
         _obj({"path": {"type": "string"}, "name": {"type": "string"}, "document": DOC}, ["path"]), _ann("Federate an IFC model", readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=False), t_open),
        ("bim_query", "Read a BIM project: what 'summary' lists the models, unsaved edits, BCF topics and IDS runs; 'tree' the spatial tree of one model; 'props' the attributes, property sets and quantities of up to 50 elements by GlobalId; 'georef' its map conversion. Example: {what:'props', model:'M1', ids:['2O2Fr$t4X7Zf8NOew3FLOH']}.",
         _obj({"what": {"type": "string", "enum": ["summary", "tree", "props", "georef"]}, "model": model, "ids": {"type": "array", "items": {"type": "string"}}, "document": DOC}, ["what"]), _ann("Read a BIM project", readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False), t_query),
        ("bim_set_properties", "Edit one element of a federated IFC model: op 'pset' sets properties of a property set (null removes one), op 'attr' sets Name, Description, ObjectType, Tag or LongName, op 'delete' removes elements by GlobalId. Each edit is one undo step and stays unsaved until bim_save. Example: {model:'M1', op:'pset', guid:'2O2Fr$t4X7Zf8NOew3FLOH', pset:'Pset_WallCommon', values:{FireRating:'REI60'}}.",
         edit_schema, _ann("Edit an IFC element", readOnlyHint=False, destructiveHint=True, idempotentHint=False, openWorldHint=False), t_set),
        ("bim_save", "Write a federated model's unsaved edits to its IFC file, or to a new .ifc or .ifczip path in a granted folder. Returns {path, bytes, edits}.",
         _obj({"model": model, "path": {"type": "string"}, "document": DOC}, ["model"]), _ann("Save an IFC model", readOnlyHint=False, destructiveHint=True, idempotentHint=False, openWorldHint=False), t_save),
        ("ids_check", "Check the project's models against an IDS file (Information Delivery Specification). Returns per model and specification how many applicable elements pass and fail, with the failing elements and reasons; bcf_out writes the failures as a BCF file. Example: {ids_path:'/work/handover.ids'}.",
         _obj({"ids_path": {"type": "string"}, "models": {"type": "array", "items": {"type": "string"}}, "bcf_out": {"type": "string"}, "document": DOC}, ["ids_path"]), _ann("Check models against IDS", readOnlyHint=False, destructiveHint=False, idempotentHint=True, openWorldHint=False), t_ids),
        ("bcf_list", "List the project's BCF topics (issues) with their status, type, author and comment count; status filters them. Example: {status:'Open'}.",
         _obj({"status": {"type": "string", "enum": ["Open", "In Progress", "Resolved", "Closed"]}, "document": DOC}), _ann("List BCF topics", readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False), t_bcf_list),
        ("bcf_add", "Add a BCF topic to the project, optionally pointing at elements by GlobalId; it is saved with the project and written out with the BCF Save command. Example: {title:'Door clashes with duct', type:'Clash', model:'M1', selection:['2O2Fr$t4X7Zf8NOew3FLOH'], comment:'Found by the clash check.'}.",
         _obj({"title": {"type": "string"}, "description": {"type": "string"}, "type": {"type": "string", "enum": ["Issue", "Clash", "Request", "Remark", "Fault", "Inquiry"]}, "status": {"type": "string", "enum": ["Open", "In Progress", "Resolved", "Closed"]}, "model": model, "selection": {"type": "array", "items": {"type": "string"}}, "comment": {"type": "string"}, "document": DOC}, ["title"]),
         _ann("Add a BCF topic", readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=False), t_bcf_add),
        ("structure_edit", "Structural frame analysis of the building's columns and beams, in millimetres, newtons and kN/m2 for floor loads. what 'list'; 'model' gives the analytical nodes, members and supports; 'settings' ({base fixed|pinned|roller, beam_ends fixed|pinned, releases {member: {start, end: fixed|pinned}}, supports {node index: kind}, materials {member: steel|concrete|timber|aluminium}, tol}); 'case' ({name, kind dead|live|snow|wind|other, self_weight, areas [{q kN/m2, slab, or roof: '' for all roofs or a roof id, per plan|surface}], members [{member, w [x,y,z] N/mm}], nodes [{node, F [Fx,Fy,Fz,Mx,My,Mz]}]}); 'combo' ({name, factors {case id: factor}}); 'standard_combos'; 'drop_case' and 'drop_combo' ({id}); 'solve' ({analysis first|second|buckling, modes 1-20, case for buckling (default the case or combination with the most load), segments per member 1-16 for second order and buckling, torsion true|false for the torsion-bending terms, default false because members have no warping stiffness and lateral torsional buckling is checked per member in design}): second is a P-Delta analysis with geometric stiffness iterated per case and combination, reporting iterations, convergence and the amplification of displacement and moment over first order; buckling gives the elastic critical load factors alpha_cr and their modes (kind global or member); 'buckling' returns the last buckling factors; 'results' ({id case or combination, sort ratio|M_kNm|deflection_mm, limit}); 'member' ({id, case}) gives N, V, T and M along it. Ratio is elastic stress over strength. 'design' ({id case or combination, limit}) checks each member to its material's code: steel to EN 1993-1-1 (section class, tension, compression, bending, shear, flexural and lateral torsional buckling, Annex B interaction) with partial factors 1.0, concrete to EN 1992-1-1 or ACI 318-19 and timber to EN 1995-1-1 or NDS 2018 by the family set in the design options (EN or US); 'design_settings' ({members {member: {ky, kz, klt, c1}}, replace}) sets buckling length factors (klt 0 = held against lateral torsional buckling) and C1.",
         _obj({"what": {"type": "string", "enum": ["list", "model", "settings", "case", "combo", "standard_combos", "drop_case", "drop_combo", "solve", "buckling", "results", "member", "design", "design_settings"]}, "values": {"type": "object"}, "document": DOC}, ["what"]),
         _ann("Analyse the structure", readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=False), t_structure),
        ("bcf_edit", "Change BCF topics and sync them. what 'edit' ({guid, status, title, description, priority, labels, due, assigned, stage, type, links, related, comment, reply_to}); 'viewpoint' ({guid, camera {position mm, direction, up, fov}, selection, hidden, isolate, colours {RRGGBB: [GlobalIds]}, clipping [{location, direction}], comment}); 'delete' ({guid}); 'open' and 'save' ({path .bcf, version 2.1|3.0}); 'server_projects' ({url, token}); 'server_connect' ({url, project, token}); 'pull'; 'push'; 'disconnect'. An access token is a secret: only use one the user gave you; it is stored in this computer's secret store, never in the project.",
         _obj({"what": {"type": "string", "enum": ["edit", "viewpoint", "delete", "open", "save", "server_projects", "server_connect", "pull", "push", "disconnect"]}, "values": {"type": "object"}, "document": DOC}, ["what"]),
         _ann("Change and sync BCF topics", readOnlyHint=False, destructiveHint=True, idempotentHint=False, openWorldHint=True), t_bcf_edit),
        ("building_add", "Author the project's own building model (BIM studio, Model area). what: 'storey' {name, height, elevation}; 'grid' {axis x|y, name, offset}; 'free_grid' {kind line {start, end} | arc {center, radius, a0, a1} | ray {center, angle, r0, r1}, name}; 'grid_move' {grid, and offset, p0/p1, center, radius, angle or a0/a1} moves a grid line and every element bound to it; 'grid_bind' {elements, grids [one or two names]}; 'storey_insert' {ref, where above|below, height} shifts the storeys over it; 'copy_to_storeys' {elements or from (a storey, all of it), storeys} copies them with their doors, windows, openings, bars and connections; 'pushpull' {element, face top|bottom|start|end|left|right|edgeN, distance}; 'from_walls' {kind slab|ceiling|roof, storey, and at [x,y] in a room or walls [ids] or neither for every closed ring, side outer|middle|inner, overhang} makes a floor, ceiling or roof whose edges follow the walls; 'follow_walls' {elements, and nothing to tie their edges to the walls beside them, side and overhang to shift them, or free true to let go}; 'wall_split' {storey, at}; 'wall_trim' {storey, near, near2, both false to extend only the first} brings two walls to one corner, near being a point on the part to keep; 'wall_turn' {elements} swaps the outer and inner side; 'wall_length' {wall, length, end start|end}; 'adopt_ifc' {model} turns an opened IFC model's walls, slabs, columns, beams, doors, windows and spaces into editable elements; 'element' one element record; 'elements' {elements:[records]} up to 2000; 'spaces' {storey} finds rooms enclosed by walls; 'mass' {programme:[{name, area m2}], storeys, at}; 'mass_to_building' with mass id; 'option' {set, name}. An element record has kind (wall, slab, roof, column, beam, stair, railing, curtain, door, window, space, mass, object, freeform), storey, and its own fields in mm: wall {start, end, thickness, height, external, layers}, slab or space {outline}, roof {outline, roof flat|single|hip, slope}, column {at or grid:[x,y]}, door or window {host wall id, at, width, height, sill}, object {definition table|cabinet|bed, at, params}. Example: {what:'element', values:{kind:'wall', storey:'L0', start:[0,0], end:[6000,0], thickness:200, external:true}}.",
         _obj({"what": {"type": "string", "enum": ["storey", "grid", "free_grid", "grid_move", "grid_bind", "storey_insert", "copy_to_storeys", "pushpull", "from_walls", "follow_walls", "wall_split", "wall_trim", "wall_turn", "wall_length", "adopt_ifc", "element", "elements", "spaces", "mass", "mass_to_building", "option"]}, "values": {"type": "object"}, "mass": {"type": "string"}, "document": DOC}, ["what"]),
         _ann("Add to the building model", readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=False), t_build),
        ("building_query", "Read the project's own building model: what 'summary' (storeys, grids, every element with spaces' areas and walls' lengths), 'check' (elements that stand in each other, spaces without names or that do not close, hosted elements without a wall, stairs and ramps outside the limits), 'objects' (the parametric object library and its parameters).",
         _obj({"what": {"type": "string", "enum": ["summary", "check", "objects"]}, "document": DOC}), _ann("Read the building model", readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False), t_building),
        ("building_export", "Write the building model as IFC through the BIM worker: schema IFC4 (default), IFC2X3 or IFC4X3; mvd reference or design; mapping names a saved exchange mapping. The path must be in a granted folder. Returns {path, elements, openings, counts, mvd}.",
         _obj({"path": {"type": "string"}, "schema": {"type": "string", "enum": ["IFC4", "IFC2X3", "IFC4X3"]}, "mvd": {"type": "string", "enum": ["reference", "design"]}, "mapping": {"type": "string"}, "document": DOC}, ["path"]),
         _ann("Export the building as IFC", readOnlyHint=False, destructiveHint=False, idempotentHint=True, openWorldHint=False), t_bexport),
        ("sheets_edit", "The building's drawing set. what 'list' returns views and sheets; 'make_set' (values {paper, replace}) makes plans, a section, elevations, schedules and a drawing list laid out on sheets; 'view' adds a view (values {type plan|section|elevation|axon|schedule|drawlist, storey, p0, p1, depth, side, schedule, scale, detail, renovation}); 'sheet' adds a sheet ({name, number, paper}); 'place' puts a view on a sheet ({sheet, view, at}); 'rules' sets graphic overrides ([{kind, status, external, material, color, lineweight, pattern, hide}]); 'titles' sets title block fields. A plan also takes look 'up' (ceiling plan), fill room|department|occupancy|floor|zone (area plan), hide [kinds], tags, marks, crop [x0,y0,x1,y1], template; type 'legend' takes of (wall, door, window, keynote, room, zone and so on). The rest take view: 'view_edit' ({view, ...fields, p0 and p1 move a section}); 'snap' ({view, p, tol}) returns a point of the model with a ref that follows it; 'note' ({view, note to change one, type dim {refs [two or more from snap], at} | row {p0, p1} dimensions every wall face crossed | angle | text {s, to ref, p} | tag {e, what mark|type|name|keynote|fire|size|area, p} | level | line}); 'note_remove' ({view, note}); 'tag_all' ({view, kind, what}); 'callout' ({view, crop, scale}); 'template' ({name, fields}); 'keynotes' ({rows {code: text}, replace}). Views are drawn from the current model every time, so they never go stale.",
         _obj({"what": {"type": "string", "enum": ["list", "make_set", "view", "sheet", "place", "rules", "titles", "view_edit", "snap", "note", "note_remove", "tag_all", "callout", "template", "keynotes"]}, "values": {"type": "object"}, "document": DOC}, ["what"]),
         _ann("Edit the drawing set", readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=False), t_sheets),
        ("sheets_publish", "Publish sheets: format pdf writes one PDF with every sheet at path; dxf or dwg write one file per sheet into the folder at path. sheets limits it to some sheet numbers. The path must be in a granted folder.",
         _obj({"format": {"type": "string", "enum": ["pdf", "dxf", "dwg"]}, "path": {"type": "string"}, "sheets": {"type": "array", "items": {"type": "string"}}, "document": DOC}, ["path"]),
         _ann("Publish the drawing set", readOnlyHint=False, destructiveHint=False, idempotentHint=True, openWorldHint=False), t_publish),
        ("coord_run", "Coordination over the federated models. what 'clash' (values {a, b, mode intersection|clearance|collision, tolerance mm, clearance mm, a_classes, b_classes, topics}) finds clashes between model a and model b (or within a) and, with topics true, adds a BCF topic per clash aimed at it; model 'B' is the project's own building. 'checks' ({model}) reports duplicate GlobalIds, missing names, elements not on a storey, duplicates and elements off their storey. 'compare' ({model, path}) compares a federated model with a newer file: added, deleted, changed GlobalIds. 'state' returns the last clash run, the compare and which linked files changed on disk. Clash sets keep a check to re-run: 'set_save' ({name, a, b, mode, tolerance, clearance, a_classes, b_classes, group_by none|a|b|class|storey, ignore_pairs [[Beam, Column]], topics}); 'sets'; 'set_run' ({set}) keeps each clash's status, assignee and BCF topic between runs and resolves clashes that are gone; 'set_items' ({set, status}); 'set_item' ({set, key, status New|Active|Reviewed|Approved|Resolved, assignee, note}); 'set_delete' ({set}).",
         _obj({"what": {"type": "string", "enum": ["clash", "checks", "compare", "state", "sets", "set_save", "set_run", "set_items", "set_item", "set_delete"]}, "values": {"type": "object"}, "document": DOC}, ["what"]),
         _ann("Run coordination checks", readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=False), t_coord),
        ("building_find", "Find building elements from a plain sentence, such as 'doors wider than 900 on level 1', 'external walls', 'rooms over 40 m2' or 'demolished walls'. Returns {ids, count, understood}; say what was understood. Lengths are mm unless a unit is given.",
         _obj({"text": {"type": "string"}, "document": DOC}, ["text"]), _ann("Find building elements", readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False), t_find),
        ("building_data", "The building's data. what 'schedule' (values {kind door|window|space|wall|element}) lists rows; 'edit_cell' ({kind, id, key, value}) edits the model through the schedule and records history; 'export' ({kind, path .csv or .xlsx}); 'expression' ({id, name, formula}) adds a computed property from the element's numbers (width*height/1e6); 'value' ({id, prop, value}, prop 'Pset.Name' for a property set) sets a value with history; 'history' ({id}); 'apply_attributes' adds the shared attribute definitions to matching elements; 'cobie' ({path .xlsx}) writes a COBie workbook. The schedule designer: 'designer_save' ({id to replace, name, source wall|door|window|space|slab|roof|column|beam|stair|railing|curtain|object|rebar|connection|mass|element|steel|systems_run|systems_equipment|site_structure|site_pipe|site_pad|punch, fields [{key, label, total none|sum|count|avg|min|max, decimals, width}], calc [{key, expr}], filters [{key, op =|!=|<|<=|>|>=|contains|empty|not empty, value}], group_by, sort [{key, desc}], totals, itemise}); 'designer_preview' (same values, not saved, lists the fields available); 'designer_list'; 'designer_show' ({id}); 'designer_edit' ({id, element, key, value}) edits the building through it; 'designer_export' ({id, path}); 'designer_delete' ({id}).",
         _obj({"what": {"type": "string", "enum": ["schedule", "edit_cell", "export", "expression", "value", "history", "apply_attributes", "cobie", "designer_list", "designer_save", "designer_preview", "designer_show", "designer_edit", "designer_export", "designer_delete"]}, "values": {"type": "object"}, "document": DOC}, ["what"]),
         _ann("Read and edit building data", readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=False), t_data),
        ("review_edit", "Drawing review in the BIM project. 'index' ({set}) reads sheet numbers and titles from PDF page labels, bookmarks and title-block text, also text drawn as lines; 'text' ({set, page}) gives a sheet's lines of text with their place and whether they were real text, drawn, read from a scan, or only likely, and says scan when the sheet is a picture without clear print; 'search' ({q, sets}) finds text across sets and counts the scanned sheets not read yet ('index' reads them, some seconds each); 'binder' ({name, sets}) groups sets as one plan set; 'scale_region' ({set, page, box [[x,y],[x,y]], scale or points and distance}) gives part of a sheet its own scale; 'verify_scale' ({set, page, points, distance}); 'annotated' ({set, path .pdf, flatten}) writes the markups into a PDF as standard annotations, or into the set's own file when path names it; flatten true draws them into the page instead. Markups already in a PDF are read when the set is added; 'sync' ({set}) takes over what another program changed since. 'marks_export' ({path .csv, .xlsx or .pdf, filter, title}) writes the list of markups. Pages: 'arrange' ({set, path of the new file, pages [3, {page, turn}, {pages '4-6'}, {blank [w, h]}, {set, page}, {file, pages}], use true to go on with it, drop}), 'combine' ({path, items [{set, pages} or {file, pages}]}) and 'split' ({set, folder, by a number of pages, 'bookmark' or ['1-3', '4'], name}). Sheet coordinates are millimetres from the page's top-left corner. what 'add_set' ({path} of a PDF, DXF or DWG); 'find_sheet' ({set, label}); 'calibrate' ({set, page, points [[x,y],[x,y]], distance mm} or {scale}, all_pages); 'mark' ({kind cloud|line|arrow|rect|ellipse|polygon|polyline|ink|highlight|text|textbox|stamp|callout|dimension|area|image|link, set, page, pts, text, subject, link {set, page} for callouts, url for link, image path for image}); 'mark_edit' ({id, status Open|Accepted|Rejected|Completed|Cancelled, reply, text}); 'marks' ({set, page, kind, status, author, text}) lists; 'toolset' ({action save|use|delete|export|import|library, name, path, library own|shared}); 'relink' ({set, path}) points a set at your own copy of its file; in a shared project 'send_file' ({set}) gives the PDF, up to 32 MB, to the team server and 'fetch_file' ({set}) gets one that somebody sent; 'punch' ({title, status, priority Low|Normal|High|Critical, trade, assignee, due, set, page, at, photos, model {model, guid, point}, note}); 'punch_edit' ({id, status, priority, photos, ...}); 'punch_list' ({status, priority, assignee, trade, text, view}); 'punch_view' ({name, filter}); 'punch_export' ({path .pdf, .csv or .xlsx, filter, view, title}); 'punch_bcf' ({path .bcf, version 2.1|3.0, filter}); 'punch_issues' ({filter, view}) adds or updates BCF topics in Issues; 'compare' ({a_set, a_page, b_set, b_page, align auto|none, or a_points and b_points}) lines the second sheet up with the first, describes the differences in words and gives the fit; 'list'.",
         _obj({"what": {"type": "string", "enum": ["list", "add_set", "find_sheet", "relink", "send_file", "fetch_file", "index", "text", "search", "binder", "calibrate", "scale_region", "verify_scale", "mark", "mark_edit", "marks", "marks_export", "annotated", "sync", "arrange", "combine", "split", "toolset", "punch", "punch_edit", "punch_list", "punch_view", "punch_export", "punch_bcf", "punch_issues", "compare"]}, "values": {"type": "object"}, "document": DOC}, ["what"]),
         _ann("Review drawing sets", readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=False), t_review),
        ("takeoff_edit", "Quantity takeoff in the BIM project. 'bid' ({overhead %, profit %, tax %, save true to keep them}) totals the job by assembly. 'find' (same values as 'count') looks for one symbol and returns every find with a score, its angle and whether it is sure, without counting; pass the ones to keep as 'finds' to 'count'. 'recipes' lists the saved formula sets and 'recipe_save' ({name, kind, formulas}) adds one. 'revision_pairs' ({a_set, b_set}) matches the sheets of two issues; 'revision' ({a_set, a_page, b_set, b_page, align auto|none, or a_points and b_points, two matching points on each}) lines the new sheet up with the earlier one and gives each item's quantity and cost on both, with what changed under it; 'revision_carry' ({a_set, b_set, pairs optional}) copies the measurements to the new issue, flags those to check, and leaves the earlier issue out of the total. what 'item' ({kind length|area|count, name, set, page, pts in sheet mm, unit_cost, labour, waste %, mark, assembly, holes [[pts]] for an area's cut-outs, depth mm for a volume, slope % for a pitched surface, colour, formulas [{name, expr in q quantity, a area, p perimeter, d depth, unit, unit_cost, labour}]}); 'count' also takes any_rotation and scales [0.5 to 2]; 'edit' ({id, ...}); 'count' ({set, page, box [x0,y0,x1,y1] around one symbol, name}) counts that symbol on every page; 'model' replaces the model items with quantities from the building; 'export' ({path .csv or .xlsx}); 'list' returns items, quantities and the total. Calibrate a sheet with review_edit first.",
         _obj({"what": {"type": "string", "enum": ["list", "item", "edit", "find", "count", "recipes", "recipe_save", "model", "export", "bid", "revision_pairs", "revision", "revision_carry"]}, "values": {"type": "object"}, "document": DOC}, ["what"]),
         _ann("Take off quantities", readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=False), t_takeoff),
        ("steel_edit", "Steel and rebar in the building. Columns and beams take a catalogue profile by name (profile 'HEA300'; beams take z and z2 for a sloped member). what 'profiles' lists the catalogue; 'connection' ({type endplate|baseplate|fin|bent|moment|clip|cap|splice|gusset, members [support, beam] or [column] or [lower, upper] or [column, brace], end, bolts {rows, cols, d, pitch, gauge, grade}, plate {t, w, h, grade}, weld, edge, gap, slot, grout, angle {a, b, t}, stiffeners}); 'autopilot' (values are rules {beam_column fin|endplate|moment|clip, beam_beam fin|clip|endplate, braces, bases, caps, splices, moment_columns [ids]}) connects every joint in one run and copes secondary beams; 'checks' gives edge distance, pitch, gauge and fit for every connection; 'parts' ({id}) lists a connection's plates, bolts and welds; 'cuts' ({member, cuts [{type cope|notch|angle|bevel, end start|end, flange top|bottom|both, length, depth, radius, web, flange_angle, angle, root}]}); 'nc1_view' ({path} of an NC1 file, or {id, piece} from the model) returns a drawing of it; 'plates_dxf' ({folder, ids}); 'strength' checks every connection that has forces to EN 1993-1-8 and names what it leaves out; 'factor_sets' lists the sets of partial factors, 'factor_save' ({name, values {gM0, gM1, gM2, gC, acc, fck, bj, spread, friction}}) keeps one from a national annex, 'factors' ({name}) uses one in this project; 'fabrication' ({ids, camber, tol_minus, tol_plus, mark punch|powder|none}; without ids for the whole project) sets what the NC1 files carry; 'lists' (nothing, or {path .xlsx}) gives members, pieces, bolts and welds with totals; 'part_sheets' ({paper, members}) draws every plate, angle and member on sheets; 'assembly' ({kind stair|ladder|handrail, storey, start [x, y], direction, rise, width, risers, going, stringer, cage, path [[x, y]], levels, rail_height, post_spacing}); 'assembly_remove' ({mark}); 'rule' ({like: a connection id} or {template}, optional column_profile and beam_profile prefixes) places that connection on every matching column-beam joint; 'mesh' ({slab, spacing, diameter, cover, layer bottom|top}); 'rebar_place' ({host beam|column|wall|slab id, cover number or {top, bottom, sides, ends}, and for a beam bottom, top, bottom_d, top_d, link_d, spacing, hooks; a column per_face or bars (round), bar_d, link_d, spacing, crank, starters; a wall vertical_d, horizontal_d, vertical_spacing, horizontal_spacing, end_bars; a footing bar_d, spacing, top, bend_up; a stair bar_d, link_d, spacing, spacing_across, waist; a door or window bar_d, bars, diagonal; what 'corbel' on a column with load and pull in kN, reach, depth, tip, distance, side 0 to 3, top; what 'corner' on a wall with other {wall id}; what 'starters' on a footing with other {column id}; what 'pilecap' on a slab with piles [[x, y]], pile, embed, load in kN) places bars, links and spirals with laps; 'rebar_marks' ({prefix}) numbers identical bars; 'rebar_rules' ({lap, anchorage, hook, hook_ext, stock, splice lap|coupler, coupler_from smallest diameter with couplers}, or nothing to read them); 'rebar_checks' gives laps, hooks, cover per face and bars at openings; 'mesh' and 'rebar_place' take trim true for bars round the openings of a slab; 'rebar_cut_openings' cuts bars at openings made after them; 'rebar_design' ({members [ids], result}, both optional) places the bars that the concrete member design asks for; 'rebar_change' ({set, spacing, diameter}); 'rebar_drag' ({set, grip move|first|last|head|tail, by [dx, dy, dz]}) moves a set, spreads it or changes its length as far as the cover allows; 'rebar_drawing' ({host}) puts the elevation of a beam or column with its bars, sections and bar list on a sheet; 'schedule' ({table} optional; bending schedule with shape codes, cover check and congestion); 'schedule_export' ({path, table}); 'shape_tables' lists the shape code tables (formCAD's open names by default); 'shape_codes' ({table}) sets the project's table; 'shape_import' ({path .csv or .json mapping shape classes to codes}) adds a table, such as one typed from a standard the user owns; 'nc1' ({folder, ids}) writes one DSTV NC1 file per member and plate; 'sequence' numbers the erection order; 'number' ({again true to start over, remove true}) gives equal pieces and assemblies one lasting mark and 'marks' lists them with their quantity; 'cut_list' ({stock [lengths mm], saw mm}) shares the members out over stock bars; bars follow their concrete by themselves, and 'rebar_follow' names the sets changed by hand that no longer fit; 'analytical' returns nodes and members.",
         _obj({"what": {"type": "string", "enum": ["profiles", "connection", "rule", "mesh", "schedule", "schedule_export", "shape_tables", "shape_codes", "shape_import", "nc1", "sequence", "analytical",
                                                                  "autopilot", "checks", "parts", "cuts", "nc1_view", "plates_dxf", "strength", "factor_sets", "factor_save", "factors", "fabrication", "lists", "part_sheets", "assembly", "assembly_remove",
                                                                  "rebar_place", "rebar_marks", "rebar_rules", "rebar_checks", "rebar_cut_openings", "rebar_design", "rebar_change", "rebar_drag", "rebar_drawing", "rebar_follow", "marks", "number", "cut_list"]}, "values": {"type": "object"}, "document": DOC}, ["what"]),
         _ann("Edit steel and rebar", readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=False), t_steel),
        ("site_edit", "Site and civil work in the BIM project, in millimetres. what 'list' returns the site; 'cloud' ({path .las .laz .e57 .csv .xyz}); 'surface' ({cloud | path | points [[x,y,z]], breaklines [[[x,y,z],...]] kept as triangle edges, soft_breaklines, outer [[x,y]], hides [[[x,y],...]], max_edge, name}); 'surface_edit' ({id, op add_points|delete_points|raise|lower|set_z|add_breakline|boundary|swap_edge|rebuild, points, inside, by, z, soft, kind outer|hide|clear, a, b}); 'points' ({points [{x, y, z, name, code}]}); 'grading' ({feature [[x,y,z],...], closed, side left|right|out|in, cut_slope, fill_slope as horizontal to 1, surface, reach}) daylights to the surface and gives cut and fill; 'grading_volume' ({id}); 'grading_balance' ({id, target net m³}) raises or drops the feature line until cut and fill balance; 'grading_paste' ({id, name}) makes a finished-ground surface; 'pad_balance' ({id, target}) finds the pad level that balances; 'mass_haul' ({id corridor, shrink}); 'alignment' ({name, start [x,y], bearing deg from north, station, elements [{type line|arc|spiral, length, turn left|right, radius, r_start, r_end (null is straight)}], profile [[station, level]]}); 'profile' ({id, step}) gives stations, grades and ground against design; 'corridor' ({alignment, assembly {lane, lanes, crossfall, shoulder, side_slope}}); 'pad' ({type pad|pond|swale, outline, z, depth}) then 'volume' ({id}) for cut and fill; 'structure' ({at, rim, invert, network storm|sanitary}); 'pipe' ({from, to, diameter}); 'check' ({min_slope, min_cover}); 'design_check' ({id, speed km/h, e_max %, friction, max_grade %}) checks radii, spiral lengths and grades; 'equations' ({id, equations [{back, ahead}]}); 'offset' ({id, offset, widen {from, to, offset}}); 'corridor_regions' ({alignment, surface, regions [{from, to, assembly {left|right|both: [subassemblies lane, shoulder, curb, sidewalk, ditch, daylight]}}], superelevation %, step}) gives sections and cut and fill volumes; 'sections' ({id}); 'catchment' ({structure, area_ha, c}); 'network_design' ({intensity mm/h, n, min_cover, min_slope, vmin, vmax}) sizes pipes by the rational method and Manning and sets inverts and the hydraulic grade; 'rain' ({cell, pond}); 'route' ({start, end, max_slope}); 'show' ({contours, bands, slopes, contour}); 'landxml_import' and 'landxml_export' ({path .xml}); 'ifc_export' ({path, link}) writes IFC 4.3 terrain, alignments, roads and the map position. "
         "Roads: 'alignment_save' ({id, name, corners [{x, y, radius, spiral}], profile [[station, level, curve length]], follow_ground, every}) makes or changes an alignment and remakes its corridors; 'corridor_make' ({alignment, regions, superelevation, targets [{side left|right, kind width|level|both, follow {alignment | offset | points}, from, to}]}) lets lanes follow a line; 'junction' ({main, side, radius, blend, main_assembly, side_assembly}); 'finish' true with 'corridor_make' or 'junction' cuts every road into the ground and keeps that finished ground up to date; 'corridor_finish' ({ids, name}) makes a separate finished ground; 'section' ({id corridor, station}); 'surface_show' ({id, visible}). "
         "Land: 'parcel_add' ({outline, name}); 'parcel_lines' ({lines [[[x,y],...]], alignments [{id, width}]}) finds every closed area; 'parcel_front' ({id, at}); 'parcel_subdivide' ({id, area_m2, frontage_m, count, rest last|keep|spread}); 'parcel_split' ({id, line | area_m2, bearing}); 'parcel_table'; 'parking' ({outline, angle 0|30|45|60|90, stall_w, stall_l, aisle, setback, island_every, accessible, accessible_w, access_aisle, entrance, keep_out}). "
         "Water: 'idf' ({table {minutes, years {\"10\": [mm/h]}} | equation {\"10\": {a, b, c}}}); 'intensity' ({years, minutes}); 'tc' ({path [{type sheet|shallow|channel|kirpich|overland|wave, length_m, slope_percent, n, p2_mm, paved, radius_m, c}]}); 'catchment' ({structure, area_ha, c, tc_min, inlet {type grate|curb|combination|slot, place grade|sag, length_m, width_m, sx_percent, sl_percent, n, bypass_to}}); 'inlets' ({years | intensity}); 'network_design' also takes {years, inlet_min}; 'storm' ({intensity | depth_mm | years, minutes, loss none|cn|constant|horton|coefficient, cn, rate, f0, fc, k, c, cell}); 'pond' ({pad | outline | stages, depth_m, side_slope, outlets [{type pipe|orifice|weir|vnotch|pump|infiltration, level_m, diameter_mm, length_m}], peak_l_s | c + area_ha + years, tc_min, allowed_l_s}). "
         "Pressure network: 'water_node' ({kind junction|reservoir|tank, at, z, demand_l_s, head_m, level_m}); 'water_link' ({kind pipe|pump, from, to, diameter, rough, curve [[l/s, m]]}); 'water_set' ({formula hw|dw, pattern}); 'water_solve' ({factor, least_m}); 'water_day' ({hours, step}); 'water_remove' ({id}). "
         "Survey: 'survey_import' ({path .csv .txt .dxf .dwg, order auto|pnezd|penzd|nezd|enzd|xyz, surface}); 'survey'; 'group' ({name, codes, except, numbers, above_m, below_m, hidden}); 'styles' ({rows [{match, mark, color, layer, breakline}]}); 'codes'; 'survey_surface' ({group}); 'traverse', 'traverse_save' and 'traverse_report' ({start, azimuth, legs [{distance, angle | azimuth, to}], close_angle, end, end_azimuth, method compass|least, path}). "
         "Maps: 'geo_list'; 'geo' ({crs EPSG code or {method tm|lcc1|lcc2, ellipsoid, lat0, lon0, k0, sp1, sp2, fe, fn}, origin [E, N, H] | lat + lon, rotation}); 'geo_find' ({lat, lon | x, y}); 'map_import' ({path .geojson .shp .tif, use auto|points|lines|parcels|surface, crs, level_field}); 'map_export' ({path, what [parcels, alignments, points, drainage, contours], surface, cell_m}). "
         "Sheets: 'sheets_along' ({alignment, paper, scale, vexag, width}) makes plan and profile sheets, 'sheets_across' ({corridor, every, scale}) cross sections, 'sheets_tables' ({tables}); 'table' and 'table_export' ({table, path .csv}); publish them with the sheet tools. 'remove' ({kind, id}) deletes one thing.",
         _obj({"what": {"type": "string", "enum": site_operations()}, "values": {"type": "object"}, "document": DOC}, ["what"]),
         _ann("Edit the site", readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=False), t_site),
        ("concept_edit", "Early design in the BIM project, in millimetres. Masses are building elements (building_add with kind mass, outline, height, storeys). what 'list' returns sun, scenes, entourage, materials, guides and masses; 'faces' ({mass}) numbers the side faces; 'pushpull' ({mass, face top or a number, distance, start and end along the face to pull only part of it}); 'make_building' ({mass, wall_thickness, slab_thickness, roof}) turns a mass into storeys, walls, slabs and a roof; 'sun' ({lat, lon, date YYYY-MM-DD, time HH:MM, utc_offset, north, shadows}); 'study' ({times, date}) gives altitude, azimuth and shadow outlines per time; 'style' ({style shaded|white|material, edges}); 'scene' ({name, camera {position, target}, style}); 'entourage' ({kind tree|person|car, at, rotation, scale}); 'guide' ({from, to}); 'sketch' ({points}) cleans a stroke into a line, arc, circle or polyline and suggests next steps; 'material' ({path .png .jpg, name}) makes a tileable texture; 'dae' ({path}) writes COLLADA.",
         _obj({"what": {"type": "string", "enum": ["list", "faces", "pushpull", "make_building", "sun", "study", "style", "scene", "entourage", "guide", "sketch", "material", "dae"]}, "values": {"type": "object"}, "document": DOC}, ["what"]),
         _ann("Shape the concept", readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=False), t_concept),
        ("systems_edit", "Building services in the BIM project, in millimetres; flows are m³/s for ducts and l/s for pipes. what 'list' returns the systems browser; 'system' ({name, type supply|return|exhaust|heating|chilled|domestic|drainage|sprinkler}); 'run' ({kind duct|pipe, system, path [[x,y,z],...], flow, shape round|rect, d, w, h, dn}); 'size' ({id, rate Pa/m, aspect, vmax m/s}) sizes a run from its flow; 'calc' ({kind round|rect|pipe, flow, rate, aspect, vmax}) sizes without a run; 'equipment' ({kind, system, at, size, name}); 'ifc' ({path, link}) writes IFC 4.3 services and links them into Coordinate for clash checks.",
         _obj({"what": {"type": "string", "enum": ["list", "system", "run", "equipment", "size", "calc", "ifc"]}, "values": {"type": "object"}, "document": DOC}, ["what"]),
         _ann("Edit building services", readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=False), t_systems),
        ("perform_edit", "Building performance. what 'list' returns the thermal model summary, whether EnergyPlus was found, and the last energy and life cycle results; 'settings' ({lat, lon, postcode, weather .epw path in a granted folder}); 'gbxml' ({path .xml}) writes gbXML 7.03; 'energy' ({weather, heating, cooling}) runs an annual EnergyPlus simulation when EnergyPlus is installed (it takes up to a few minutes); 'materials' lists the model's materials with their mapped factor and suggestions; 'factors' ({q, source oekobaudat|clf|openepd, unit}) searches the factor library; 'map' ({material, factor id or null}) sets a material's factor; 'import' ({path, kind clf|openepd}) adds the CLF baselines spreadsheet or openEPD declarations the user downloaded; 'lifecycle' ({path optional}) gives A1-A3 kg CO2e from the mapped factors, with the owner's own CSV table (material, unit m3|m2|kg, factor, density) winning where given; 'quantities' lists the quantities. Report figures from the results with their sources, never estimates.",
         _obj({"what": {"type": "string", "enum": ["list", "settings", "gbxml", "energy", "lifecycle", "quantities", "materials", "map", "factors", "import"]}, "values": {"type": "object"}, "document": DOC}, ["what"]),
         _ann("Analyse performance", readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=False), t_perform),
    ]
