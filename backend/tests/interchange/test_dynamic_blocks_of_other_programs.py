"""A dynamic block of another program: its parameters, grips and actions hang on the block as objects of their own, some of a kind whose
fields nobody has published. All of them must still be in the file after it was opened, changed and saved again."""

import ezdxf
import pytest
from ezdxf.lldxf.extendedtags import ExtendedTags
from ezdxf.lldxf.types import dxftag

from app.doc import entities as E
from app.interchange import dwg, dwgraw, dwgread, dxfobjs, files
from app.interchange.dwgcodec.bits import BitWriter

VERSIONS = {"R2000": 2000, "R2004": 2004, "R2007": 2007, "R2010": 2010, "R2013": 2013, "R2018": 2018}
EXPR = {"parent": -1, "major": 25, "minor": 55, "value_type": -9999, "node_id": 1, "el_major": 25, "el_minor": 55, "eval_flag": 0}
SPOT = {"prop_infos": [{"n": 0, "conns": []}, {"n": 0, "conns": []}], "prop_id": 0, "show_properties": 1, "chain_actions": 0}


def ref(handle, code=4):
    return {"code": code, "ref": int(handle, 16)}


def dynamic_door(year):
    doc = ezdxf.new("R2018" if year >= 2004 else "R2000", setup=False)
    door = doc.blocks.new("DOOR")
    leaf, frame = door.add_line((0, 0), (900, 0)), door.add_circle((0, 0), 20)
    graph_dict = door.block_record.new_extension_dict().dictionary
    made = {}

    def put(kind, owner, record, raw=False):
        o = doc.objects.new_entity(dxfobjs.CARRY_TYPE, {"owner": owner})
        rec = {"_name": kind, "_entity": False, "handle": int(o.dxf.handle, 16), **record}
        if raw:
            rec = dwgraw.opened({**rec, "_raw": True, "_mtail": (43, bytes([0x5A, 0x12, 0x80, 0xFF, 0x01, 0xA0])), "_htail": raw})
        o.store_tags(ExtendedTags([dxftag(0, dxfobjs.CARRY_TYPE), dxftag(5, o.dxf.handle), dxftag(330, owner)] + [dxftag(*t) for t in dxfobjs.pack(rec, "AcDb" + kind.title(), lambda x: "%X" % x["ref"], year, kind)]))
        made[kind] = o.dxf.handle
        return o.dxf.handle

    states = [{"name": "Open", "ents": [{"h": ref(leaf.dxf.handle)}], "params": []}, {"name": "Closed", "ents": [{"h": ref(frame.dxf.handle)}], "params": []}]
    owner = graph_dict.dxf.handle
    vis = put("BLOCKVISIBILITYPARAMETER", owner, {**EXPR, **SPOT, "name": "Visibility", "def_point": (1.5, 2.5, 0.0), "code_281": 1, "label": "State", "description": "Türzustand",
                                                 "code_91": 0, "ents": [{"h": ref(leaf.dxf.handle)}, {"h": ref(frame.dxf.handle)}], "states": states})
    w = BitWriter()
    w.h(4, int(vis, 16))
    w.h(5, int(leaf.dxf.handle, 16))
    turn = put("BLOCKROTATIONPARAMETER", owner, {}, raw=(w.pos, w.getvalue()))
    nodes = [{"index": i, "flags": 32, "next": -1, "expr": ref(h, 3), "edges": [{"v": -1}] * 4} for i, h in enumerate((vis, turn))]
    top = put("ACAD_EVALUATION_GRAPH", owner, {"last_node": 1, "last_edge": 0, "nodes": nodes, "edges": []})
    graph_dict["ACAD_ENHANCEDBLOCK"] = doc.entitydb[top]
    doc.modelspace().add_blockref("DOOR", (100, 100))
    doc.modelspace().add_line((0, 0), (1, 1))
    dxfobjs.add_classes(doc, [dxfobjs.CARRY_CLASS])
    return doc


def written(tmp_path, version):
    mid, out = tmp_path / "mid.dxf", tmp_path / "door.dwg"
    dynamic_door(VERSIONS[version]).saveas(mid)
    notes = dwg.dxf_to_dwg(str(mid), str(out), version)
    assert len(notes) == 1, notes
    return str(out)


def parts(path):
    """What hangs on the block, with every reference replaced by what it points at."""
    recs = dwgread.read(path)["records"]
    names = {h: "%s %s" % (r["_name"], r.get("name") or "") for h, r in recs.items()}

    def seen(v):
        if isinstance(v, dict):
            if "ref" in v and "code" in v:
                return [v["code"], names.get(v["ref"], v["ref"])]
            return {k: seen(x) for k, x in v.items()}
        if isinstance(v, (list, tuple)):
            return [seen(x) for x in v]
        return v

    out = {}
    for r in recs.values():
        if r["_name"].startswith("BLOCK") and r["_name"] not in ("BLOCK", "BLOCK_HEADER", "BLOCK_CONTROL") or r["_name"] == "ACAD_EVALUATION_GRAPH":
            body = {k: seen(v) for k, v in r.items() if k not in ("handle", "type", "_htail", "_hraw", "size_bits")}
            body["links"] = [seen(x) for x in dwgraw.opened(r)["raw_refs"]]
            out[r["_name"]] = body
    return out


@pytest.mark.parametrize("version", VERSIONS)
def test_parameters_grips_and_actions_are_still_there_after_two_saves(tmp_path, version):
    path = written(tmp_path, version)
    first = parts(path)
    assert set(first) == {"BLOCKVISIBILITYPARAMETER", "BLOCKROTATIONPARAMETER", "ACAD_EVALUATION_GRAPH"}
    assert [s["name"] for s in first["BLOCKVISIBILITYPARAMETER"]["states"]] == ["Open", "Closed"]
    assert first["BLOCKROTATIONPARAMETER"]["links"] == [[4, "BLOCKVISIBILITYPARAMETER Visibility"], [5, "LINE "]]
    for _ in range(2):
        d, report, _kind = files.read_any(path)
        assert not report.warnings, report.warnings
        d.add_entity(E.Line(start=[5, 5, 0], end=[9, 9, 0]))
        saved = files.write_any(d, path, version)
        assert not [n for n in saved.notes if "not written" in n], saved.notes
        assert parts(path) == first
        assert len([e for e in d.entities("model") if e.kind == "insert"]) == 1


def test_a_part_that_only_one_version_can_hold_is_named_when_another_is_written(tmp_path):
    d, _report, _kind = files.read_any(written(tmp_path, "R2018"))
    out = str(tmp_path / "older.dwg")
    for version, lost in (("R2010", {"part of a dynamic block": 1}), ("R2018", {})):
        ahead = files.Report()
        assert files.foretell(d, ".dwg", version, ahead) == VERSIONS[version] and ahead.dropped == lost
    saved = files.write_any(d, out, "R2010")
    assert any("BLOCKROTATIONPARAMETER" in n and "2018" in n for n in saved.notes), saved.notes
    assert saved.dropped == {"part of a dynamic block": 1} and "parts of dynamic blocks" in saved.warnings[0]
    assert set(parts(out)) == {"BLOCKVISIBILITYPARAMETER", "ACAD_EVALUATION_GRAPH"}
