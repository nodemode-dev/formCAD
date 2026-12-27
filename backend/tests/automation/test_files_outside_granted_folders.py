"""An outside agent or a macro reads files in the folders a person granted and nowhere else, whatever the argument is called."""
import contextlib
import json
import os
import re
import shutil
import sys
import threading
import types

import pytest

from app.automation import forms, macros
from app.cmd import barred, registry
from app.core import guard
from app.doc.service import service
from tests.conftest import FIXTURES
from tests.support.engine import HEADER

WATCH = {"root": "", "seen": []}
LOOKING = threading.local()


def _look(path):
    root, seen = WATCH["root"], WATCH["seen"]
    if not root or getattr(LOOKING, "busy", False):
        return
    LOOKING.busy = True
    try:
        text = os.fsdecode(path) if isinstance(path, (str, bytes, os.PathLike)) else ""
        real = os.path.realpath(text) if text else ""
        if real.startswith(root):
            seen.append(real)
    except (ValueError, OSError):
        pass
    finally:
        LOOKING.busy = False


def _heard(event, args):
    if event == "open" and args:
        _look(args[0])


@pytest.fixture(scope="module")
def ears():
    """Every file Python opens is announced by the audit hook; PDF files are opened by the PDF library itself, so its door is watched too."""
    import pypdfium2 as pdfium

    sys.addaudithook(_heard)
    real = pdfium.PdfDocument

    class Watched(real):
        def __init__(self, source, *a, **k):
            _look(source)
            super().__init__(source, *a, **k)

    pdfium.PdfDocument = Watched
    yield
    pdfium.PdfDocument = real
    WATCH["root"] = ""


@contextlib.contextmanager
def listening(folder):
    WATCH["seen"] = []
    WATCH["root"] = os.path.realpath(str(folder)).rstrip(os.sep) + os.sep
    try:
        yield WATCH["seen"]
    finally:
        WATCH["root"] = ""


@contextlib.contextmanager
def calling(who, files=()):
    mark, held = guard.CALLER.set(who), guard.FILES.set(tuple(str(f) for f in files))
    try:
        yield
    finally:
        guard.FILES.reset(held)
        guard.CALLER.reset(mark)


SMALL = {
    ".scr": "LINE 0,0 7,7 \n", ".lin": "*SECRET,x\nA,1,-1\n", ".pat": "*SECRET,x\n0,0,0,0,1\n", ".csv": "a,b\n1,2\n", ".json": '{"format": "x"}', ".graph": "{}",
    ".txt": "a,b\n1,2\n", ".fcstb": "{}",
}


def picture():
    import numpy as np

    from app.output import pngwrite

    return pngwrite.encode(np.zeros((8, 8, 3), dtype=np.uint8))


@pytest.fixture()
def place(engine, ears, tmp_path):
    before = macros.load_settings()
    granted, outside = tmp_path / "granted", tmp_path / "outside"
    granted.mkdir()
    outside.mkdir()
    shutil.copy(FIXTURES / "doc-basic.fcad", outside / "secret.fcad")
    shutil.copy(FIXTURES / "dxf" / "survival-r12.dxf", outside / "secret.dxf")
    shutil.copy(FIXTURES / "plot" / "sheet-layout1.pdf", outside / "secret.pdf")
    shutil.copy(FIXTURES / "interchange" / "blocks-nested.3dm", outside / "secret.3dm")
    (outside / "secret.png").write_bytes(picture())
    for ext, text in SMALL.items():
        (outside / ("secret" + ext)).write_text(text)
    macros.save_settings({**before, "agentFolders": [str(granted)]})
    registry.load_modules()
    yield types.SimpleNamespace(granted=granted, outside=outside, root=tmp_path)
    macros.save_settings(before)


@pytest.fixture()
def desk(engine, place):
    """A drawing of the person's in the granted folder, made again when a command under test closes it."""
    held = {"doc": None}

    def current():
        doc = held["doc"]
        if doc is None or doc.id not in service.docs:
            d = engine.new_doc()
            PLAIN["handles"] = [d.command("line", points=[[0, 0], [5, 5]])["result"]["handles"][0]]
            PLAIN["handle"] = d.command("table", point=[0, 0], rows=2, cols=2)["result"]["handle"]
            d.command("saveas", path=str(place.granted / "host.fcad"))
            held["doc"] = doc = service.docs[d.id]
        doc.runner.script = None
        return doc

    yield current
    for d in list(service.docs.values()):
        if d.path.startswith(str(place.root)) or d is held["doc"]:
            service.close(d, True)


def agent(doc, command, /, **args):
    with calling("agent"):
        return doc.get_runner().run_command(command, args)


class Asked(dict):
    """Arguments that write down which names the command looks for."""

    def __init__(self, given, names):
        super().__init__(given)
        self.names = names

    def get(self, key, default=None):
        self.names.add(key)
        return super().get(key, default)

    def __getitem__(self, key):
        self.names.add(key)
        return super().__getitem__(key)

    def __contains__(self, key):
        self.names.add(key)
        return super().__contains__(key)


WORD = re.compile(r"^[a-z][a-z0-9_]{1,16}$")
SWITCHES = ("action", "op", "mode", "what", "kind", "type")
PLAIN = {"point": [0, 0], "at": [0, 0], "center": [0, 0], "scale": 1, "rotation": 0, "handle": 0, "handles": [], "points": [[0, 0], [1, 1]], "page": 1, "width": 1, "height": 1}
NEVER = {"reinit"}


def words_of(fn, seen, depth=0) -> set:
    """The words a command's code compares its arguments with, to find its actions."""
    if fn in seen or depth > 3:
        return set()
    seen.add(fn)
    got: set = set()

    def walk(code):
        for const in code.co_consts:
            if isinstance(const, str):
                got.add(const)
            elif isinstance(const, (tuple, frozenset)):
                got.update(x for x in const if isinstance(x, str))
            elif isinstance(const, types.CodeType):
                walk(const)
        for name in code.co_names:
            held = fn.__globals__.get(name)
            if isinstance(held, (dict, tuple, list, set)) and len(held) < 80:
                got.update(x for x in held if isinstance(x, str))
            elif isinstance(held, types.FunctionType) and held.__module__ == fn.__module__:
                got.update(words_of(held, seen, depth + 1))

    walk(fn.__code__)
    return {w for w in got if WORD.match(w)}


def survey_args(desk, place, who, files=()):
    """Runs every command with the outside files in each of its arguments; the commands that opened one, and how many commands and calls there were."""
    caught, commands, calls = {}, 0, 0
    kinds = [str(p) for p in sorted(place.outside.iterdir())]
    drawing = str(place.outside / "secret.dxf")

    def run(spec, args, names):
        nonlocal calls
        calls += 1
        doc = desk()
        with listening(place.outside) as seen, calling(who, files):
            doc.runner.run_command(spec.name, Asked(args, names))
        if seen:
            caught.setdefault(spec.name, (sorted(set(map(os.path.basename, seen))), args))

    for name in sorted(registry.COMMANDS):
        spec = registry.COMMANDS[name]
        if spec.execute is None or name in NEVER:
            continue
        commands += 1
        names = set(forms._args_of(spec.execute))
        run(spec, {}, names)
        switch = next((s for s in SWITCHES if s in names), None)
        plots = spec.group == "output"
        actions = [{}] + ([{switch: w} for w in sorted(words_of(spec.execute, set()))[:40]] if switch and not plots else [])
        for act in actions:
            if act:
                run(spec, act, names)
            keys = {k for k in names if isinstance(k, str)} - set(act)
            plain = {k: v for k, v in PLAIN.items() if k in keys}
            for path in kinds if not act and not plots else [drawing, str(place.outside / "secret.json")]:
                run(spec, {**{k: path for k in keys if k not in PLAIN}, **plain, **act}, names)
            if not act and not plots:
                for key in sorted(keys):
                    run(spec, {**{k: v for k, v in plain.items() if k != key}, key: drawing}, names)
    return caught, commands, calls


@pytest.mark.slow
def test_no_command_opens_an_outside_file_named_in_any_argument(desk, place):
    caught, commands, calls = survey_args(desk, place, "agent")
    assert commands > 800 and calls > 8000
    assert caught == {}


@pytest.mark.slow
def test_no_command_opens_an_outside_file_a_macro_names_in_any_argument(desk, place):
    caught, commands, _ = survey_args(desk, place, "macro", (place.granted,))
    assert commands > 800
    assert caught == {}


@pytest.mark.slow
def test_no_command_opens_an_outside_file_typed_at_any_prompt(desk, place):
    caught, prompts = {}, 0

    def drive(name, first, path):
        nonlocal prompts
        doc = desk()
        runner = doc.runner
        with listening(place.outside) as seen, calling("agent"):
            runner.run_command(name, {"inputs": list(first)})
            for _ in range(8):
                p = runner.current_prompt()
                if p is None:
                    break
                if p.free_text or p.kind() == "text":
                    prompts += 1
                    runner.submit(path)
                else:
                    runner.submit("")
        with listening(place.outside) as later:
            for _ in range(8):
                if runner.run is None:
                    break
                runner.submit("")
            if runner.run is not None:
                runner.cancel()
        if seen or later:
            caught.setdefault(name, (sorted(set(map(os.path.basename, seen + later))), first))

    for name in sorted(registry.COMMANDS):
        if name in NEVER or name.startswith("close"):
            continue
        doc = desk()
        with calling("agent"):
            doc.runner.run_command(name, {"inputs": []})
            p = doc.runner.current_prompt()
            options = list(p.options) if p is not None else []
            doc.runner.cancel()
        for first in [()] + [(o,) for o in options]:
            for ext in (".dxf", ".fcad", ".pdf", ".json"):
                for path in (str(place.outside / ("secret" + ext)), '"%s"' % (place.outside / ("secret" + ext))):
                    drive(name, first, path)
    assert prompts > 300
    assert caught == {}


READERS = [
    ("insert", {"name": ".dxf", "point": [0, 0]}),
    ("insert", {"name": ".fcad", "point": [0, 0]}),
    ("insert", {"file": ".dxf", "name": "X", "point": [0, 0]}),
    ("xattach", {"path": ".fcad"}),
    ("-xref", {"action": "attach", "path": ".dxf"}),
    ("compare", {"other": ".fcad"}),
    ("recover", {"path": ".fcad"}),
    ("recover", {"path": ".dxf"}),
    ("imageattach", {"path": ".png", "point": [0, 0]}),
    ("pdfattach", {"path": ".pdf", "point": [0, 0]}),
    ("pdfimport", {"path": ".pdf"}),
    ("layout.template", {"path": ".fcad"}),
    ("linetype", {"load": "*", "file": ".lin"}),
    ("hatch.patterns", {"path": ".pat"}),
    ("hatch.patterns", {"text": ".pat"}),
    ("hatch", {"pattern": ".pat", "points": [[1, 1]]}),
    ("script", {"path": ".scr"}),
    ("rscript", {"path": ".scr"}),
    ("graphimport", {"path": ".graph"}),
    ("designtable", {"action": "import", "path": ".csv"}),
    ("stylesmanager", {"action": "load", "path": ".fcstb"}),
    ("standards", {"action": "link", "standard": ".fcad"}),
    ("new", {"template": ".fcad"}),
    ("qnewtemplate", {"template": ".fcad"}),
    ("open", {"path": ".fcad"}),
    ("open", {"path": ".dxf"}),
    ("import", {"path": ".dxf"}),
]


@pytest.mark.parametrize("name,args", READERS, ids=lambda v: v if isinstance(v, str) else "-".join(sorted(v)))
def test_the_file_is_refused_where_it_is_opened_even_without_the_check_by_name(desk, place, monkeypatch, name, args):
    monkeypatch.setattr(barred, "args_refusal", lambda *a: "")
    given = {k: str(place.outside / ("secret" + v)) if isinstance(v, str) and v.startswith(".") else v for k, v in args.items()}
    absent = {k: v.replace("secret.", "absent.") if isinstance(v, str) else v for k, v in given.items()}
    doc = desk()
    with listening(place.outside) as seen:
        here = agent(doc, name, **given)["error"]
        gone = agent(desk(), name, **absent)["error"]
    assert seen == []
    assert "outside the folders granted to this agent" in here
    assert gone.replace("absent", "secret") == here, "the answer tells whether the file exists"


def test_no_way_of_writing_the_path_gets_around_the_check(desk, place, monkeypatch):
    monkeypatch.setattr(barred, "args_refusal", lambda *a: "")
    monkeypatch.setenv("HOME", str(place.outside))
    link, bare = place.granted / "link.dxf", place.granted / "bare"
    link.symlink_to(place.outside / "secret.dxf")
    (place.granted / "bare.fcad").symlink_to(place.outside / "secret.fcad")
    (place.granted / "way").symlink_to(place.outside)
    shutil.copy(place.outside / "secret.dxf", place.granted / "mine.dxf")
    monkeypatch.chdir(place.outside)
    doc = desk()
    ways = [link, bare, place.granted / "way" / "secret.dxf", place.outside / "secret", "%s/../outside/secret.dxf" % place.granted, "~/secret.dxf", "secret.dxf", "./secret.dxf", '"%s"' % (place.outside / "secret.dxf")]
    with listening(place.outside) as seen:
        for way in ways:
            said = agent(doc, "insert", name=str(way), point=[0, 0])
            assert "outside the folders" in said["error"], way
    assert seen == []
    assert 'Block "secret" not found.' == agent(doc, "insert", name="secret", point=[0, 0])["error"]
    done = agent(doc, "insert", name=str(place.granted / "mine"), point=[0, 0])
    assert done["error"] == "" and done["result"]["block"] == "mine"


def test_a_person_uses_any_file_as_before(desk, place):
    doc = desk()
    with listening(place.outside) as seen:
        done = doc.runner.run_command("insert", {"name": str(place.outside / "secret"), "point": [3, 4]})
        assert doc.runner.run_command("pdfattach", {"path": str(place.outside / "secret.pdf"), "point": [0, 0]})["error"] == ""
    assert done["error"] == "" and {os.path.basename(p) for p in seen} >= {"secret.fcad", "secret.pdf"}
    ref = doc.drawing.get(done["result"]["handle"])
    assert ref.block == "secret" and list(ref.position)[:2] == [3.0, 4.0] and doc.drawing.spaces["block:secret"]
    assert doc.runner.run_command("compare", {"other": str(place.outside / "secret.fcad")})["error"] == ""
    assert doc.runner.run_command("hatch.patterns", {"path": str(place.outside / "secret.pat")})["result"]["added"] == ["SECRET"]
    doc.runner.run_command("hatch.patterns", {"clear": True})
    assert doc.runner.run_command("script", {"path": str(place.outside / "secret.scr")})["error"] == ""


def test_a_macro_reads_its_own_folder_and_no_other(engine, desk, place):
    doc = desk()
    shutil.copy(place.outside / "secret.dxf", place.granted / "mine.dxf")
    url = "/api/docs/%s" % doc.id
    token = guard.issue_run_token((url,), (str(place.granted),))

    def macro(command, /, **args):
        return engine.raw("POST", url + "/command", token=token, json={"command": command, "args": args}).json()

    try:
        with listening(place.outside) as seen:
            said = macro("insert", name=str(place.outside / "secret.dxf"), point=[0, 0])
            assert "granted to this macro" in said["error"]
            for line in ("INSERT", '"%s"' % (place.outside / "secret.dxf")):
                engine.raw("POST", url + "/input", token=token, json={"text": line})
        assert seen == [] and not doc.drawing.tables["blocks"].has("secret")
        doc.runner.cancel()
        assert macro("insert", name=str(place.granted / "mine.dxf"), point=[0, 0])["result"]["block"] == "mine"
    finally:
        guard.revoke_run_token(token)


def test_an_agents_script_stays_the_agents_when_the_window_moves_it_on(desk, place):
    from app.cmd import script

    doc = desk()
    lines = ["HATCH.PATTERNS " + json.dumps({"text": str(place.outside / "secret.pat")})]
    with calling("agent"):
        script.start(doc.runner, "agent's", list(lines))
    with listening(place.outside) as seen:
        doc.runner.state()
    assert seen == [] and "outside the folders" in doc.runner.error
    assert guard.CALLER.get() == ""


def references(engine, place):
    """host.fcad in the granted folder refers to near.fcad beside it, which refers to far.fcad outside; host also refers to far.fcad itself."""
    def made(path, *refs):
        d = engine.new_doc()
        d.command("circle", center=[1, 2], radius=3)
        d.command("saveas", path=str(path))
        for r in refs:
            assert d.command("xattach", path=str(r))["error"] == ""
        d.command("save")
        engine.post(d.url("/close"), {"force": True})

    made(place.outside / "far.fcad")
    made(place.granted / "near.fcad", place.outside / "far.fcad")
    made(place.granted / "refs.fcad", place.granted / "near.fcad", place.outside / "far.fcad")
    return place.granted / "refs.fcad"


def loaded(doc):
    from app.doc import xref

    return {r["name"]: r["state"] for r in xref.listing(doc.drawing)}


def test_a_drawing_an_agent_opens_leaves_references_outside_unloaded_and_says_so(engine, desk, place):
    from app.doc import container

    path = references(engine, place)
    container.SEEN.clear()
    with listening(place.outside) as seen, calling("agent"):
        doc = service.open(str(path))
    assert seen == []
    assert loaded(doc) == {"far": "unresolved", "near": "loaded", "near|far": "unresolved"}
    notes = "\n".join(doc.xref_notes)
    assert 'Xref "far" not loaded: The file far.fcad is outside the folders granted to this agent.' in notes and 'nested xref "near|far" not loaded' in notes
    with listening(place.outside) as seen:
        for name in ("xopen", "-xref"):
            said = agent(doc, name, name="far", action="reload")
            assert "outside the folders" in said["error"] + " ".join(said["output"])
    assert seen == []
    assert doc.get_runner().run_command("-xref", {"action": "reload_all"})["error"] == ""
    assert set(loaded(doc).values()) == {"loaded"}
    service.close(doc, True)


def test_a_person_keeps_the_references_they_loaded_when_an_agent_works_on_the_drawing(engine, desk, place):
    path = references(engine, place)
    doc = service.open(str(path))
    assert set(loaded(doc).values()) == {"loaded"}
    held = {s: len(h) for s, h in doc.drawing.spaces.items()}
    assert held["block:far"] == held["block:near|far"] == 1
    with listening(place.outside) as seen:
        for name in ("far", "near"):
            assert "left as it is" in agent(doc, "-xref", action="reload", name=name)["error"]
        done = agent(doc, "-xref", action="reload_all")
        assert done["error"] == "" and "left as it is" in " ".join(done["output"])
        for args in ({"action": "path", "name": "near", "path": str(place.outside / "secret.dxf")}, {"action": "attach", "path": str(place.outside / "secret.dxf")}):
            assert agent(doc, "-xref", **args)["error"]
        with calling("agent"):
            assert service.open(str(path)) is doc
        assert "outside the folders" in agent(doc, "xopen", name="far")["error"]
    assert seen == []
    assert set(loaded(doc).values()) == {"loaded"} and {s: len(h) for s, h in doc.drawing.spaces.items()} == held
    service.close(doc, True)


def test_an_agent_plots_a_persons_drawing_without_reading_its_pictures(engine, desk, place):
    from app import display

    doc = desk()
    for name, file in (("imageattach", "secret.png"), ("pdfattach", "secret.pdf")):
        assert doc.runner.run_command(name, {"path": str(place.outside / file), "point": [0, 0]})["error"] == ""
    with listening(place.outside) as seen, calling("agent"):
        shown = display.build(doc)
        for kind in ("pdf", "png", "svg"):
            out = place.granted / ("plot." + kind)
            doc.runner.run_command("plot", {"path": str(out), "format": kind})
            assert doc.runner.error == "" and out.stat().st_size > 0
    assert seen == []
    assert shown.count(b'"t":"img"') == 2, "the picture has gone from the display list the person's window shares"


def test_the_lines_of_an_outside_pdf_are_not_read_for_an_agent(place):
    from app.doc.underlays import UnderlayError
    from app.output import pdfvector

    full = str(place.outside / "secret.pdf")
    with listening(place.outside) as seen, calling("agent"), pytest.raises(UnderlayError, match="outside the folders granted"):
        pdfvector.read(full)
    assert seen == []
    assert pdfvector.read(full)
    with calling("agent"), pytest.raises(UnderlayError, match="outside the folders granted"):
        pdfvector.read(full)


def test_a_linked_table_does_not_read_an_outside_file_for_an_agent(desk, place):
    doc = desk()
    table = next(e for e in doc.drawing.ents.values() if e.kind == "table")
    table.link = {"path": str(place.outside / "secret.csv"), "start_row": 0}
    from app.cmd.commands import tables

    with listening(place.outside) as seen, calling("agent"), pytest.raises(Exception, match="outside the folders"):
        tables.read_link(table.link["path"], str(place.granted))
    assert seen == []
    assert tables.read_link(table.link["path"], str(place.granted))[1] == [["a", "b"], ["1", "2"]]


def test_an_assembly_an_agent_opens_does_not_load_a_component_from_outside(engine, place):
    from app.assembly import parts
    from app.doc import container

    far = place.outside / "secret.fcad"
    parts.forget()
    container.SEEN.clear()
    with listening(place.outside) as seen, calling("agent"), pytest.raises(parts.PartLoadError):
        parts.load(str(far))
    assert seen == []
    first = parts.load(str(far))
    with calling("agent"):
        assert parts.load(str(far)) is first
