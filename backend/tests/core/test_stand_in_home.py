import tempfile
from pathlib import Path

from tests.conftest import DATA, REAL_HOME, STAND_IN_HOME


def _inside(path: Path) -> bool:
    resolved = Path(path).resolve()
    return resolved == STAND_IN_HOME or STAND_IN_HOME in resolved.parents


def test_the_home_folder_the_tests_see_is_a_temporary_one_and_not_the_persons():
    assert _inside(Path.home())
    assert Path.home().resolve() != REAL_HOME


def test_the_data_folder_with_no_override_resolves_inside_the_temporary_home(monkeypatch):
    from app.core import config

    monkeypatch.delenv("FORMCAD_DATA_DIR", raising=False)
    monkeypatch.delenv("FORMCAD_PORTABLE", raising=False)
    assert config.data_dir_source() == "default"
    assert _inside(config.data_dir())


def test_keys_the_tests_save_stay_out_of_the_key_store_of_the_system():
    from app.services import secrets

    assert secrets.where()["store"] == "file"


def test_the_engine_writes_its_session_token_into_the_test_data_folder_not_under_the_persons_home(engine):
    assert (DATA / "session.token").read_text(encoding="utf-8").strip() == engine.token
    assert Path(tempfile.gettempdir()).resolve() in DATA.resolve().parents
