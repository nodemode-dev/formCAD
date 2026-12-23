import json
import random


def content(doc) -> str:
    shot = doc.snapshot()
    return json.dumps({k: shot[k] for k in ("entities", "order", "tables", "header")})


def random_edit(doc, dice) -> None:
    order = doc.snapshot()["order"]["model"]
    some = dice.sample(order, min(len(order), dice.randint(1, 5)))
    base, to = ["%d,%d" % (dice.randint(-50, 50), dice.randint(-50, 50)) for _ in range(2)]
    do = {
        "draw": lambda: doc.type(*dice.choice([("LINE", base, "60,61", ""), ("PLINE", base, "70,3", "9,80", "C"), ("CIRCLE", base, "7"), ("TEXT", base, "3", "0", "note")])),
        "move": lambda: doc.command("move", handles=some, delta=[3, 4, 0]),
        "copy": lambda: doc.command("copy", handles=some, delta=[1, 9, 0]),
        "rotate": lambda: doc.command("rotate", handles=some, base=[0, 0, 0], angle=30),
        "scale": lambda: doc.command("scale", handles=some, base=[0, 0, 0], factor=1.5),
        "erase": lambda: doc.command("erase", handles=some[:2]),
        "group": lambda: doc.command("group", handles=some),
    }
    do["draw" if len(order) < 6 else dice.choice(sorted(do))]()


def test_undo_and_redo_walk_a_long_random_history_back_and_forth_exactly_and_it_saves_the_same(doc, docs, tmp_path):
    dice = random.Random(71)
    states = [content(doc)]
    while len(states) < 40:
        random_edit(doc, dice)
        now = content(doc)
        if now != states[-1]:
            states.append(now)
    at = len(states) - 1
    for step in [-1] * 9 + [1] * 4 + [-1] * at + [1] * at + [-1, 1]:
        if not 0 <= at + step < len(states):
            continue
        (doc.undo if step < 0 else doc.redo)()
        at += step
        assert content(doc) == states[at], "state %d" % at
    doc.save(tmp_path / "history.fcad")
    again = docs.open(tmp_path / "history.fcad")
    before, after = json.loads(states[at]), json.loads(content(again))
    assert after["entities"] == before["entities"] and after["order"]["model"] == before["order"]["model"]


def test_undoing_a_deleted_layer_puts_it_back_in_its_place_in_the_list(doc):
    def names():
        return [r["name"] for r in doc.snapshot()["tables"]["layers"]]

    doc.put("/layers", {"ops": [{"op": "new", "name": n} for n in ("Walls", "Doors", "Windows")]})
    before = names()
    assert before[-3:] == ["Walls", "Doors", "Windows"]
    doc.put("/layers", {"ops": [{"op": "delete", "names": ["Walls"]}]})
    after = names()
    assert after == [n for n in before if n != "Walls"]
    doc.undo()
    assert names() == before
    doc.redo()
    assert names() == after
