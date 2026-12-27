"""Schedules know which rooms an element belongs to, its layers and its sizes."""


def table(doc, source, keys, **more):
    r = doc.post("/building/designer/preview", {"name": "x", "source": source, "fields": [{"key": k} for k in keys], **more})
    return [x["cells"] for x in r["table"] if x["type"] == "row"]


def test_a_door_a_wall_and_a_column_name_their_rooms_and_one_element_can_be_asked_for(doc):
    corners = [[0, 0], [8000, 0], [8000, 5000], [0, 5000]]
    out = doc.post("/building/elements/batch", {"elements": [
        *({"kind": "wall", "storey": "L0", "start": a, "end": b, "thickness": 200, "height": 3000} for a, b in zip(corners, corners[1:] + corners[:1])),
        {"kind": "wall", "storey": "L0", "start": [4000, 0], "end": [4000, 5000], "thickness": 100, "height": 3000}]})["result"]
    wall = out[4]
    door = doc.post("/building/elements", {"kind": "door", "host": wall, "at": 2000, "width": 900, "height": 2100})["result"]["id"]
    for name, x0, x1 in (("Office", 100, 3950), ("Hall", 4050, 7900)):
        doc.post("/building/elements", {"kind": "space", "storey": "L0", "outline": [[x0, 100], [x1, 100], [x1, 4900], [x0, 4900]], "height": 2800, "name": name})
    col = doc.post("/building/elements", {"kind": "column", "storey": "L0", "at": [6000, 2500], "height": 3000, "profile": {"kind": "rect", "w": 300, "d": 300}})["result"]["id"]
    assert table(doc, "door", ["id", "rooms"]) == [[door, "Office, Hall"]]
    assert table(doc, "column", ["rooms"]) == [["Hall"]]
    rows = dict(table(doc, "wall", ["id", "rooms"]))
    assert rows[wall] == "Office, Hall" and rows[out[1]] == "Hall" and rows[out[3]] == "Office" and rows[out[0]] == "Office, Hall"
    one = table(doc, "element", ["id", "area_m2", "volume_m3"], filters=[{"key": "id", "op": "=", "value": wall}])
    assert len(one) == 1 and one[0][0] == wall
    assert abs(one[0][1] - (4.8 * 3.0 - 0.9 * 2.1)) < 0.02 and abs(one[0][2] - one[0][1] * 0.1) < 1e-3
    assert table(doc, "column", ["id"], filters=[{"key": "id", "op": "=", "value": col}]) == [[col]]
