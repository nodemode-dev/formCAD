"""No command offers an agent a name that it does not read."""

import re

import pytest

from tests.automation.test_agent_words import agent  # noqa: F401


PASSED_ON = {
    "bconnect": "building/detailing.py", "bview": "building/sheets.py", "bramp": "building/ramps.py", "mleader": "cmd/commands/mleaders.py", "revedit": "drawann/revisions.py", "layer.": "doc/layerops.py", "plot": "output/request.py",
}


def test_no_command_offers_a_name_it_does_not_read():
    """What is written down by hand has to be read: by the command itself, by the feature or element it makes, or by the code it hands everything to."""
    from pathlib import Path

    import app
    from app.automation import forms, params
    from app.building import params as building
    from app.cmd import registry

    registry.load_modules()
    root, odd = Path(app.__path__[0]), []
    for name, spec in registry.COMMANDS.items():
        if spec.execute is None:
            continue
        read = params.Found()
        fn = params._function(spec.execute)
        params._enter(fn, {"args"}, read, 0, set())
        known = set(read) | set(params._own(spec)) | (set(building.of(name[1:]) or ()) if name in params.ELEMENTS else set())
        known |= set(forms._args_of(spec.execute))
        if "picked" in fn.__code__.co_names:
            known |= {"faces", "edges"}
        place = next((p for k, p in PASSED_ON.items() if name.startswith(k)), "")
        code = (root / place).read_text() if place else ""
        odd += [(name, n) for n in params.shown(spec) if n not in known and not re.search(r"[\"']%s[\"']" % n, code)]
        curated = forms.CURATED.get(name)
        odd += [(name, n) for n in (curated[0] if curated else ()) if n not in known and not re.search(r"[\"']%s[\"']" % n, code)]
    assert odd == []


@pytest.mark.parametrize("command", ["plot", "exportpdf", "svgout", "publish"])
def test_a_plot_refuses_a_name_it_does_not_read(agent, doc, tmp_path, command):  # noqa: F811
    doc.type("CIRCLE", "0,0", "5")
    for given, words in (({"style": "monochrome.ctb"}, "did you mean style_table"), ({"quux": 1}, "does not know quux")):
        got = agent(command, given, doc.id)
        assert got["ok"] is False and words in got["error"] and "style," not in got["error"], got


def test_a_revision_is_changed_by_the_names_that_are_told(agent, doc):  # noqa: F811
    from app.automation import params
    from app.cmd import registry

    assert set(params.shown(registry.COMMANDS["revedit"])) == {"rev", "description", "date", "approved"}
