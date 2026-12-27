from urllib.parse import quote

import pytest

from tests.support.engine import Refused


def test_a_full_path_is_answered_and_a_bare_name_is_not_looked_up_where_the_engine_runs(engine, tmp_path):
    here = tmp_path / "plan.pdf"
    here.write_bytes(b"x")
    ask = lambda p: engine.get("/api/files/there?path=%s" % quote(str(p)))["there"]  # noqa: E731
    assert ask(here) is True and ask(tmp_path / "other.pdf") is False and ask(tmp_path) is True
    for name in ("pyproject.toml", "app", "../x"):
        with pytest.raises(Refused) as refused:
            ask(name)
        assert refused.value.status == 400


def test_the_window_is_told_where_new_files_belong(engine, data_dir):
    assert engine.get("/api/capabilities")["projectsDir"] == str(data_dir / "Projects")
