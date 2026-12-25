"""Groups live in the drawing's group table; a DXF or DWG file holds them as GROUP objects in the dictionary ACAD_GROUP."""

from ezdxf.entities.dxfgroups import DXFGroup

from app.doc import groups
from app.interchange import dxfobjs

MARK = "_groups"


def _listed(objs, handle: str) -> list:
    """The members in the order the file lists them; ezdxf keeps them as a set."""
    row = ((objs or {}).get("items") or {}).get(handle.upper())
    pairs = dxfobjs.parse(row[2]) if row else ()
    return [int(v.strip(), 16) for c, v in pairs if c == 340]


def read(doc, d, objs, private: dict) -> None:
    table = d.tables[groups.TABLE]
    own = {str(r["name"]).casefold(): r for r in table.values()}
    found, taken = {}, []
    for name, g in doc.groups:
        if not isinstance(g, DXFGroup) or not name:
            continue
        there = {int(e.dxf.handle, 16) for e in g}
        order = [h for h in dict.fromkeys(_listed(objs, g.dxf.handle)) if h in there] or sorted(there)
        members = [h for h in order if h in d.ents and not d.ents[h].owner.startswith("block:")]
        if not members:
            continue
        old = own.get(name.casefold()) or {}
        if set(old.get("members") or ()) == set(members):
            members = old["members"]
        found[name.casefold()] = {"name": name, "description": str(g.dxf.get("description", "") or ""), "selectable": bool(g.dxf.get("selectable", 1)),
                                  "unnamed": name.startswith("*"), "members": members, "serial": old.get("serial", 0), "handle": str(g.dxf.handle)}
        taken.append(name.upper())
    written = {str(n).casefold() for n in private.get(MARK) or ()}
    rows = [r for k, r in own.items() if k not in found and k not in written] + list(found.values())
    top = max([r.get("serial", 0) for r in rows], default=0)
    for r in rows:
        if not r.get("serial"):
            top += 1
            r["serial"] = top
    table.load_list(sorted(rows, key=lambda r: r["serial"]))
    if objs:
        objs["groups"] = taken


def write(doc, d) -> list:
    """Returns the names of the groups that are in the file as groups."""
    made = []
    db = doc.entitydb
    spaces = {lay.layout_key for lay in doc.layouts}
    for rec in groups.all_groups(d):
        ents = [e for e in (db.get("%X" % h) for h in rec["members"]) if e is not None and e.is_alive and e.dxf.owner in spaces]
        ents = [e for e in ents if e.dxf.owner == ents[0].dxf.owner]
        if not ents or rec["name"] in doc.groups:
            continue
        g = doc.groups.new(rec["name"], str(rec.get("description") or ""), bool(rec.get("selectable", True)))
        if rec.get("handle") and rec["handle"] not in db:
            db.reset_handle(g, rec["handle"])
        g.dxf.unnamed =int(rec["name"].startswith("*"))
        g.set_data(ents)
        if len(ents) == len(rec["members"]):
            made.append(rec["name"])
    return made
