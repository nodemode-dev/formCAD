import pytest

from app.part import registry
from tests.interchange.common import cmd
from tests.solids import kit

pytestmark = pytest.mark.kernel

TUBE = {"shape": "rect_tube", "w": 40, "h": 40, "t": 3}
WALL = 40 * 40 - 34 * 34
NEAR = dict(rel=1e-6)
BOX = 60 * 40 * 20.0
FRAME = WALL * 500.0
AWAY = [[[200, 0, 0], [200, 0, 500]]]
FAR = [[[400, 0, 0], [400, 0, 300]]]


def frame(doc, lines=AWAY, **args):
    return doc.command("weldframe", lines=lines, profile=dict(TUBE), **args)["result"]["id"]


def volumes(doc):
    return sorted(round(b["volume"], 3) for b in kit.mass(doc)["bodies"]) if kit.bodies(doc) else []


def near(*want):
    return pytest.approx(sorted(want), **NEAR)


def lanes(doc):
    return {f["id"]: f["lane"] for f in kit.tree(doc)["features"]}


def holding(doc, volume):
    return next(b for b in kit.mass(doc)["bodies"] if b["volume"] == pytest.approx(volume, **NEAR))


def all_fine(doc):
    bad = [f["state"]["message"] for f in kit.tree(doc)["features"] if f["state"]["status"] not in ("ok", "warning")]
    return not bad


def plate(doc, x=0.0, depth=10):
    return kit.extrude(doc, kit.rectangle(doc, x, 100, x + 10, 110), depth)


@pytest.fixture()
def part(doc):
    kit.metric(doc)
    return doc


@pytest.fixture()
def old_way(monkeypatch):
    return lambda on: monkeypatch.setattr(registry.TYPES["weld_frame"], "own_body", not on)


def test_the_weldframe_command_keeps_the_body_made_before_it(part):
    base = kit.box(part, 60, 40, 20)
    before = kit.bodies(part)[0]
    assert volumes(part) == near(BOX)
    fid = frame(part)
    assert volumes(part) == near(BOX, FRAME)
    kept = holding(part, BOX)
    assert kept["handle"] == before["handle"] and kept["name"] == before["name"]
    assert lanes(part)[fid] == fid and lanes(part)[base] == ""


def test_the_http_route_keeps_the_body_made_before_it(part):
    kit.box(part, 60, 40, 20)
    made = kit.add(part, "weld_frame", {"members": [{"a": AWAY[0][0], "b": AWAY[0][1], "profile": TUBE}]})
    assert made["state"]["status"] == "ok"
    assert volumes(part) == near(BOX, FRAME)


def test_the_preview_shows_both_bodies_and_leaves_the_part_alone(part, monkeypatch):
    from app.part import preview
    from app.solid import work

    kit.box(part, 60, 40, 20)
    seen = []
    real = preview.scene_mod.build

    def build(doc, *a):
        solids = [e for e in doc.drawing.ents.values() if e.kind == "solidbody"]
        seen.append(sorted(work.kcall("body_props", {"id": work.worker_id(doc.drawing, e), "eps": 1e-9})["volume"] for e in solids))
        return real(doc, *a)

    monkeypatch.setattr(preview.scene_mod, "build", build)
    part.post("/part/preview", {"type": "weld_frame", "params": {"members": [{"a": AWAY[0][0], "b": AWAY[0][1], "profile": TUBE}]}})
    assert seen[-1] == near(BOX, FRAME)
    assert volumes(part) == near(BOX)


def test_a_frame_that_comes_first_is_the_part_body_and_later_features_build_on_it(part):
    kit.rectangle(part, 0, 0, 5, 5)
    fid = frame(part)
    assert lanes(part)[fid] == "" and volumes(part) == near(FRAME)
    plate(part)
    assert all_fine(part)
    assert kit.volume(part) == pytest.approx(FRAME + 1000, **NEAR)
    assert len(kit.bodies(part)) == 1


def test_two_frames_and_a_body_are_three_bodies(part):
    kit.box(part, 60, 40, 20)
    frame(part)
    frame(part, FAR)
    assert volumes(part) == near(BOX, FRAME, WALL * 300)


def test_two_frames_alone_are_two_bodies(part):
    frame(part)
    frame(part, FAR)
    assert volumes(part) == near(FRAME, WALL * 300)


def test_a_frame_put_in_the_middle_leaves_every_other_body_feature_alone(part):
    base = kit.box(part, 60, 40, 20)
    kit.sketch(part, None, ("RECTANG", "10,10", "20,20"), face=kit.face_ref(base, "cap:end"))
    kit.cut(part, kit.tree(part)["features"][-1]["id"], 5, flip=True)
    assert volumes(part) == near(BOX - 500)
    fid = frame(part, after=base)
    assert all_fine(part)
    assert volumes(part) == near(BOX - 500, FRAME)
    order = [f["id"] for f in kit.tree(part)["features"]]
    assert order.index(fid) == order.index(base) + 1


def test_a_frame_put_before_the_first_extrude_does_not_join_it(part):
    label = kit.rectangle(part, 0, 0, 60, 40)
    kit.extrude(part, label, 20)
    frame(part, after=kit.tree(part)["features"][0]["id"])
    assert all_fine(part) and volumes(part) == near(BOX, FRAME)


def test_the_rollback_bar_hides_and_returns_the_frame_only(part):
    base = kit.box(part, 60, 40, 20)
    fid = frame(part)
    part.post("/part/rollback", {"to": base})
    assert volumes(part) == near(BOX)
    part.post("/part/rollback", {"to": None})
    assert volumes(part) == near(BOX, FRAME)
    part.post("/part/rollback", {"to": base})
    other = frame(part, FAR)
    assert volumes(part) == near(BOX, WALL * 300)
    part.post("/part/rollback", {"to": None})
    assert volumes(part) == near(BOX, FRAME, WALL * 300)
    assert lanes(part)[fid] == fid and lanes(part)[other] == other


def test_features_after_the_frame_land_on_the_body_they_name(part):
    base = kit.box(part, 60, 40, 20)
    fid = frame(part)
    plate(part)
    assert volumes(part) == near(BOX + 1000, FRAME)
    kit.sketch(part, None, ("RECTANG", "10,10", "20,20"), face=kit.face_ref(base, "cap:end"))
    kit.cut(part, kit.tree(part)["features"][-1]["id"], 5, flip=True)
    assert volumes(part) == near(BOX + 500, FRAME)
    pushed = kit.add(part, "push_pull", {"distance": 10}, {"faces": [kit.face_ref(fid, "M1:f9")]})
    assert pushed["lane"] == fid and pushed["state"]["status"] == "ok"
    assert volumes(part) == near(BOX + 500, WALL * 510)


def test_a_profile_sketched_on_the_body_does_not_swallow_that_body(part):
    base = kit.box(part, 60, 40, 20)
    kit.sketch(part, None, ("RECTANG", "0,0", "10,10"), face=kit.face_ref(base, "cap:end"))
    label = kit.tree(part)["features"][-1]["label"]
    part.command("weldframe", lines=AWAY, profile=label)
    assert volumes(part) == near(BOX, 100 * 500)


def test_an_edited_frame_keeps_its_body_and_undo_and_redo_step_through(part):
    kit.box(part, 60, 40, 20)
    frame(part)
    handle = holding(part, FRAME)["handle"]
    part.command("weldmember", action="add", a=FAR[0][0], b=FAR[0][1], profile=dict(TUBE))
    both = holding(part, FRAME + WALL * 300)
    assert both["handle"] == handle and len(kit.bodies(part)) == 2
    part.undo()
    assert volumes(part) == near(BOX, FRAME)
    part.undo()
    assert volumes(part) == near(BOX)
    part.redo(2)
    assert volumes(part) == near(BOX, FRAME + WALL * 300)


def test_cut_list_and_step_export_hold_both_bodies(part, docs, tmp_path):
    kit.box(part, 60, 40, 20)
    frame(part)
    part.command("weldendcap", member="M1", end="end", thickness=5)
    rows = part.get("/weld/cutlist")["rows"]
    assert sorted((r["kind"], r["qty"]) for r in rows) == [("end_cap", 1), ("member", 1)]
    assert next(r["length"] for r in rows if r["kind"] == "member") == pytest.approx(500)
    total = kit.volume(part)
    path = tmp_path / "both.step"
    cmd(part, "export", path=str(path), format="step")
    back = docs("back")
    kit.metric(back)
    cmd(back, "import", path=str(path))
    assert kit.volume(back) == pytest.approx(total, rel=1e-6)
    assert sum(b["summary"]["solids"] for b in kit.bodies(back)) == sum(b["summary"]["solids"] for b in kit.bodies(part))


def test_moving_a_first_frame_behind_the_body_keeps_the_body(part):
    fid = frame(part)
    last = plate(part)
    assert len(kit.bodies(part)) == 1
    part.post("/part/reorder", {"id": fid, "after": last})
    assert volumes(part) == near(1000, FRAME)


def test_save_and_open_keep_both_bodies_and_the_names_of_the_faces(part, docs, tmp_path):
    kit.box(part, 60, 40, 20)
    fid = frame(part)
    want = holding(part, FRAME)
    path = tmp_path / "frame.fcad"
    part.save(path)
    part.close()
    again = docs.open(path)
    assert volumes(again) == near(BOX, FRAME)
    out = kit.add(again, "push_pull", {"distance": 10}, {"faces": [kit.face_ref(fid, "M1:f9")]})
    assert out["state"]["status"] == "ok"
    assert volumes(again) == near(BOX, WALL * 510)
    assert holding(again, WALL * 510)["handle"] == want["handle"]


def names_of(doc):
    from app.doc.service import service

    d = service.docs[doc.id].drawing
    return dict(d.header["PARTTREE"]["names"])


def saved_the_old_way(part, old_way, path, build):
    old_way(True)
    out = build()
    part.save(path)
    part.close()
    old_way(False)
    return out


def test_a_drawing_saved_with_a_lost_body_gets_it_back_when_rebuilt(part, docs, old_way, tmp_path):
    path = tmp_path / "old.fcad"

    def build():
        base = kit.box(part, 60, 40, 20)
        fid = frame(part)
        kit.add(part, "push_pull", {"distance": 10}, {"faces": [kit.face_ref(fid, "M1:f9")]})
        plate(part)
        assert len(kit.bodies(part)) == 1
        assert kit.volume(part) == pytest.approx(WALL * 510 + 1000, **NEAR)
        return base, fid, kit.bodies(part)[0], names_of(part)

    _base, fid, shown, names = saved_the_old_way(part, old_way, path, build)
    doc = docs.open(path)
    doc.post("/part/rebuild", {"force": False})
    assert all_fine(doc)
    assert volumes(doc) == near(BOX, WALL * 510 + 1000)
    frame_now = holding(doc, WALL * 510 + 1000)
    assert frame_now["handle"] == shown["handle"] and frame_now["name"] == shown["name"]
    assert len({b["name"] for b in kit.bodies(doc)}) == 2
    now = names_of(doc)
    assert {k: now.get(k) for k in names} == names
    assert doc.get("/weld/cutlist")["rows"][0]["length"] == pytest.approx(500)
    before = kit.tree(doc)
    doc.post("/part/rebuild", {"force": True})
    assert lanes(doc) == {f["id"]: f["lane"] for f in before["features"]}
    assert volumes(doc) == near(BOX, WALL * 510 + 1000)
    twice = tmp_path / "new.fcad"
    doc.save(twice)
    doc.close()
    assert volumes(docs.open(twice)) == near(BOX, WALL * 510 + 1000)


def test_an_old_drawing_with_the_frame_in_the_middle_repairs_the_broken_features(part, docs, old_way, tmp_path):
    path = tmp_path / "middle.fcad"

    def build():
        base = kit.box(part, 60, 40, 20)
        kit.sketch(part, None, ("RECTANG", "10,10", "20,20"), face=kit.face_ref(base, "cap:end"))
        kit.cut(part, kit.tree(part)["features"][-1]["id"], 5, flip=True)
        frame(part, after=base)
        assert not all_fine(part)

    saved_the_old_way(part, old_way, path, build)
    doc = docs.open(path)
    doc.post("/part/rebuild", {})
    assert all_fine(doc)
    assert volumes(doc) == near(BOX - 500, FRAME)


def test_an_old_drawing_with_two_frames_gets_all_three_bodies(part, docs, old_way, tmp_path):
    path = tmp_path / "two.fcad"

    def build():
        kit.box(part, 60, 40, 20)
        frame(part)
        frame(part, FAR)
        assert volumes(part) == near(WALL * 300)

    saved_the_old_way(part, old_way, path, build)
    doc = docs.open(path)
    doc.post("/part/rebuild", {})
    assert volumes(doc) == near(BOX, FRAME, WALL * 300)


def test_an_old_drawing_rolled_back_before_the_frame_keeps_its_body_when_rolled_forward(part, docs, old_way, tmp_path):
    path = tmp_path / "rolled.fcad"

    def build():
        base = kit.box(part, 60, 40, 20)
        frame(part)
        part.post("/part/rollback", {"to": base})
        return kit.bodies(part)[0]["handle"]

    handle = saved_the_old_way(part, old_way, path, build)
    doc = docs.open(path)
    doc.post("/part/rollback", {"to": None})
    assert volumes(doc) == near(BOX, FRAME)
    assert holding(doc, BOX)["handle"] == handle


def test_an_old_drawing_that_only_holds_a_frame_is_not_changed(part, docs, old_way, tmp_path):
    path = tmp_path / "fine.fcad"

    def build():
        frame(part)
        plate(part)
        return kit.mass(part)["bodies"], lanes(part)

    was, tied = saved_the_old_way(part, old_way, path, build)
    doc = docs.open(path)
    doc.post("/part/rebuild", {})
    now = kit.mass(doc)["bodies"]
    assert [(b["handle"], b["name"]) for b in now] == [(b["handle"], b["name"]) for b in was]
    assert now[0]["volume"] == pytest.approx(was[0]["volume"], **NEAR)
    assert lanes(doc) == tied


def test_a_member_drawn_without_an_id_can_be_changed_by_the_id_the_cut_list_shows(part):
    frame(part, AWAY + FAR)
    assert not part.command("weldmember", action="edit", id="M2", b=[400, 0, 200])["error"]
    assert volumes(part) == near(FRAME + WALL * 200)
    assert not part.command("weldmember", action="remove", id="M1")["error"]
    assert [r["members"] for r in part.get("/weld/cutlist")["rows"]] == [["M2"]]
    assert volumes(part) == near(WALL * 200)


def test_a_suppressed_or_deleted_body_does_not_take_the_frame_with_it(part):
    base = kit.box(part, 60, 40, 20)
    part.post("/part/features/%s/suppress" % base, {"suppressed": True})
    frame(part)
    assert volumes(part) == near(FRAME)
    part.post("/part/features/%s/suppress" % base, {"suppressed": False})
    assert volumes(part) == near(BOX, FRAME)
    part.delete("/part/features/%s" % base)
    assert volumes(part) == near(FRAME)


def test_undoing_the_repair_of_an_old_drawing_brings_the_old_picture_back(part, docs, old_way, tmp_path):
    path = tmp_path / "undo.fcad"

    def build():
        kit.box(part, 60, 40, 20)
        frame(part)

    saved_the_old_way(part, old_way, path, build)
    doc = docs.open(path)
    doc.command("weldendcap", member="M1", end="end", thickness=5)
    assert len(kit.bodies(doc)) == 2 and holding(doc, BOX)
    doc.undo()
    assert volumes(doc) == near(FRAME)
    doc.redo()
    assert len(kit.bodies(doc)) == 2 and holding(doc, BOX)
