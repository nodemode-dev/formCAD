import json

import pytest

DCL = """// a door panel
door : dialog {
  label = "Door size";
  : boxed_column { label = "Leaf";
    : edit_box { label = "&Width"; key = "wid"; edit_width = 8; value = "900"; }
    : popup_list { label = "Side"; key = "side"; }
    : radio_row { key = "hand"; : radio_button { label = "Left"; key = "left"; value = "1"; } : radio_button { label = "Right"; key = "right"; } }
    : toggle { label = "Frame"; key = "frame"; }
  }
  : image { key = "pic"; width = 10; height = 3; color = 0; }
  errtile;
  ok_cancel;
}
"""
LSP = """
(defun c:doordlg (/ id go)
  (setq id (load_dialog "door.dcl") go nil)
  (if (new_dialog "door" id)
    (progn
      (start_list "side") (mapcar 'add_list '("Inside" "Outside")) (end_list)
      (start_image "pic") (fill_image 0 0 (dimx_tile "pic") (dimy_tile "pic") 5) (vector_image 0 0 10 10 1) (end_image)
      (action_tile "wid" "(if (< (atof $value) 600) (set_tile \\"error\\" \\"Too narrow\\") (set_tile \\"error\\" \\"\\"))")
      (action_tile "frame" "(mode_tile \\"side\\" (if (= $value \\"1\\") 1 0))")
      (action_tile "accept" "(setq w (atof (get_tile \\"wid\\")) s (get_tile \\"side\\") h (get_tile \\"hand\\")) (done_dialog 1)")
      (setq go (start_dialog))
      (unload_dialog id)
      (if (= go 1) (command "_.RECTANG" '(0 0) (list w (if (= h "right") 80.0 40.0))) (princ "stopped"))))
  (princ))
"""


@pytest.fixture
def door(doc):
    from app.lisp import support

    import os

    base = support.primary()
    os.makedirs(base, exist_ok=True)
    for name, text in (("door.dcl", DCL), ("door.lsp", LSP)):
        with open(os.path.join(base, name), "w", encoding="utf-8") as fh:
            fh.write(text)
    doc.type('(load "door")')
    return doc


def tiles(node, out=None):
    out = {} if out is None else out
    out[node["key"]] = node
    for k in node["tiles"]:
        tiles(k, out)
    return out


def size(doc):
    v = [p["p"] for p in doc.only("lwpolyline")["vertices"]]
    return max(x for x, _ in v), max(y for _, y in v)


def test_a_dialog_shows_its_parts_and_answers_each_change(door):
    door.type("DOORDLG")
    d = door.last["dialog"]
    t = tiles(d["root"])
    assert d["root"]["label"] == "Door size" and t["wid"]["value"] == "900" and t["side"]["list"] == ["Inside", "Outside"]
    assert t["hand"]["value"] == "left" and [x[0] for x in t["pic"]["draw"]] == ["fill", "line"]
    door.type(json.dumps({"round": d["round"], "tile": "wid", "value": "500"}))
    d = door.last["dialog"]
    assert tiles(d["root"])["error"]["value"] == "Too narrow"
    door.type(json.dumps({"round": d["round"], "tile": "frame", "value": "1"}))
    d = door.last["dialog"]
    assert tiles(d["root"])["side"]["enabled"] is False
    door.type(json.dumps({"round": d["round"], "tile": "accept", "values": {"wid": "750", "right": "1"}}))
    assert door.idle() and "dialog" not in door.last
    assert size(door) == (750.0, 80.0)


def test_a_dialog_can_be_answered_by_typing(door):
    door.type("DOORDLG", "wid=820", "Right", "")
    assert door.idle() and size(door) == (820.0, 80.0)


@pytest.mark.parametrize("end", ["Cancel", None])
def test_a_dialog_can_be_left_without_a_change(door, end):
    door.type("DOORDLG")
    door.type(end) if end else door.cancel()
    assert door.idle() and door.entities() == []


def test_a_mistake_in_a_dialog_file_names_its_line(doc):
    from app.lisp import dcl

    with pytest.raises(dcl.DclError) as err:
        dcl.parse('a : dialog {\n label = "x";\n : button { key = ; }\n}', "a.dcl")
    assert "a.dcl line 3" in err.value.msg


@pytest.mark.parametrize("form, want", [
    ("(vl-sort-i '(3 1 2) '<)", "(1 2 0)"), ('(vl-list* 1 2 \'(3))', "(1 2 3)"), ('(vl-string-position 44 "a,b")', "1"), ('(cvunit 1 "inch" "mm")', "25.4"), ("(boole 6 12 10)", "6"),
    ('(progn (setenv "Office" "A1") (getenv "OFFICE"))', '"A1"'), ('(snvalid "a*b")', "nil"), ('(progn (command "_.LINE" "0,0" "10,0" "") (osnap \'(5.1 0.1) "_mid"))', "(5.0 0.0 0.0)"),
    ('(progn (setq f (vl-filename-mktemp "x.txt") h (open f "w")) (write-line "hi" h) (close h) (setq h (open f "r") c (read-char h)) (close h) (list c (vl-file-size f) (vl-file-delete f) (findfile f)))', "(104 3 T nil)"),
])
def test_routine_functions(doc, form, want):
    doc.type(form)
    assert doc.output()[-1] == want, doc.output()
