import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from tests.support.engine import Refused

M = 1000.0


def scan(path, east=0.0):
    x, y = np.meshgrid(np.arange(0.0, 60.0, 2.0), np.arange(0.0, 40.0, 2.0))
    p = np.column_stack([x.ravel() + east, y.ravel(), 10.0 + 0.1 * x.ravel()])
    path.write_text("\n".join("%.3f %.3f %.3f" % tuple(r) for r in p))
    return len(p)


@pytest.fixture
def store(data_dir):
    root = data_dir / "clouds"
    shutil.rmtree(root, ignore_errors=True)
    yield root
    shutil.rmtree(root, ignore_errors=True)


@pytest.fixture
def project(docs, tmp_path, store):
    d = docs("Scanned")
    n = scan(tmp_path / "scan.xyz")
    cloud = d.post("/site/clouds", {"path": str(tmp_path / "scan.xyz")})["result"]
    d.save(tmp_path / "scanned.fcad")
    d.close()
    d.count, d.cid = n, cloud["id"]
    return d


def seen(d, cid):
    """How many points the view gets, read piece by piece as the view does."""
    i = d.get("/site/clouds/%s/lod" % cid)
    raw = b"".join(d.engine.raw("GET", d.url("/site/clouds/%s/part" % cid), params={"start": n[4], "count": n[5]}).content for n in i["nodes"])
    return len(np.frombuffer(raw, "<f4").reshape(-1, 3))


def whole(d, cid, count):
    assert [c["missing"] for c in d.get("/site")["clouds"]] == [False]
    assert seen(d, cid) == count
    made = d.post("/site/surfaces", {"cloud": cid})["result"]
    r = d.post("/site/do/surface_report", {"id": made["id"]})["result"]
    assert (r["plan_area_m2"], r["mean_slope_percent"]) == pytest.approx((58 * 38, 10), abs=0.01)


def test_a_point_cloud_is_there_after_closing_and_opening_the_project(project, docs, tmp_path):
    whole(docs.open(tmp_path / "scanned.fcad"), project.cid, project.count)


def test_a_point_cloud_follows_save_as_and_a_copied_file_and_outlasts_its_removal_in_one_of_them(project, docs, tmp_path):
    first = docs.open(tmp_path / "scanned.fcad")
    first.save(tmp_path / "other name.fcad")
    first.close()
    shutil.copy(tmp_path / "scanned.fcad", tmp_path / "copy.fcad")
    gone = docs.open(tmp_path / "copy.fcad")
    gone.delete("/site/clouds/" + project.cid)
    assert gone.get("/site")["clouds"] == []
    whole(docs.open(tmp_path / "other name.fcad"), project.cid, project.count)
    gone.undo()
    whole(gone, project.cid, project.count)


def test_a_second_start_of_the_program_finds_the_point_cloud(project, docs, tmp_path, data_dir, repo):
    rec = docs.open(tmp_path / "scanned.fcad").get("/site")["clouds"][0]
    code = "import json, sys; from app.site import clouds, store; print('nodes', sum(n[5] for n in clouds.index(store.cloud_place({'clouds': {'P1': json.loads(sys.argv[1])}}, 'P1'))['nodes']))"
    r = subprocess.run([sys.executable, "-c", code, json.dumps(rec)], cwd=repo / "backend", env={**os.environ, "FORMCAD_DATA_DIR": str(data_dir)}, capture_output=True, text=True, timeout=120)
    assert "nodes %d" % project.count in r.stdout, r.stderr[-1500:]


def test_on_another_computer_the_cloud_is_said_to_be_missing_and_is_read_again_from_its_file(project, docs, tmp_path, store):
    shutil.rmtree(store)
    away = tmp_path / "elsewhere"
    away.mkdir()
    shutil.move(tmp_path / "scan.xyz", away / "renamed.xyz")
    d = docs.open(tmp_path / "scanned.fcad")
    assert [c["missing"] for c in d.get("/site")["clouds"]] == [True]
    with pytest.raises(Refused, match="not on this computer"):
        d.post("/site/surfaces", {"cloud": project.cid})
    assert d.post("/site/do/cloud_look", {"id": project.cid})["result"]["path"] == ""
    np.savetxt(tmp_path / "short.xyz", [[0, 0, 10], [58, 0, 15.8], [58, 38, 15.8]])
    with pytest.raises(Refused, match="other points"):
        d.post("/site/do/cloud_find", {"id": project.cid, "path": str(tmp_path / "short.xyz")})
    d.post("/site/do/cloud_find", {"id": project.cid, "path": str(away / "renamed.xyz")})
    whole(d, project.cid, project.count)
    d.save()
    d.close()
    whole(docs.open(tmp_path / "scanned.fcad"), project.cid, project.count)


def test_a_file_beside_the_project_is_offered_and_grid_coordinates_land_in_the_same_place(docs, tmp_path, store):
    n = scan(tmp_path / "far.xyz", east=500000.0)
    d = docs()
    first = d.post("/site/clouds", {"path": str(tmp_path / "far.xyz")})["result"]
    d.save(tmp_path / "far.fcad")
    d.close()
    shutil.rmtree(store)
    moved = tmp_path / "moved"
    moved.mkdir()
    for f in ("far.xyz", "far.fcad"):
        shutil.move(tmp_path / f, moved / f)
    d = docs.open(moved / "far.fcad")
    found = d.post("/site/do/cloud_look", {"id": first["id"]})["result"]["path"]
    assert found == str(moved / "far.xyz")
    d.post("/site/do/geo", {"crs": {"method": "local", "name": "Moved"}, "origin": [499000, 0, 0]})
    again = d.post("/site/do/cloud_find", {"id": first["id"], "path": found})["result"]
    assert np.allclose(again["bbox"], first["bbox"], atol=0.01) and seen(d, first["id"]) == n


def test_a_cloud_left_in_a_folder_of_an_older_version_is_found_and_folders_of_others_stay(project, docs, tmp_path, store):
    from app.site import clouds
    from app.site import store as S

    d = docs.open(tmp_path / "scanned.fcad")
    p = np.loadtxt(tmp_path / "scan.xyz") * M
    shutil.rmtree(store)
    for folder, q in (("aaa", p + 5 * M), ("bbb", p), ("ccc", p[:50])):
        (store / folder).mkdir(parents=True)
        clouds.build(q, str(store / folder / project.cid))
        np.save(store / folder / (project.cid + "-ground.npy"), q)
    before = sorted(str(f) for f in Path(store).rglob("*"))
    rec = {k: v for k, v in d.get("/site")["clouds"][0].items() if k not in ("missing", "store", "grid")}
    assert S.cloud_stem(rec) == str(store / "bbb" / project.cid)
    whole(d, project.cid, project.count)
    d.delete("/site/clouds/" + project.cid)
    assert sorted(str(f) for f in Path(store).rglob("*")) == before


def test_a_project_file_cannot_name_a_cloud_folder_outside_the_store(store):
    from app.site import store as S

    for bad in ("../../etc", "/etc", "a" * 39 + "/", 7):
        assert S.cloud_stem({"id": "../../x", "store": bad, "count": 1, "bbox": [[0, 0, 0], [1, 1, 1]]}) == ""
