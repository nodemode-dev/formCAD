import os
import stat

import pytest

from app.core import private

pytestmark = pytest.mark.skipif(os.name == "nt", reason="Windows guards the folder by its place in the person's profile")


def mode(path):
    return stat.S_IMODE(os.stat(path).st_mode)


def test_the_apps_own_folder_is_closed_to_others_and_a_chosen_one_only_inside(tmp_path):
    for name in ("own", "chosen"):
        (tmp_path / name / "team").mkdir(parents=True)
        (tmp_path / name / "Projects").mkdir()
        for p in (tmp_path / name, tmp_path / name / "team", tmp_path / name / "Projects"):
            p.chmod(0o755)
    assert private.close(tmp_path / "own", True) and private.close(tmp_path / "chosen", False)
    assert mode(tmp_path / "own") == 0o700
    assert (mode(tmp_path / "chosen"), mode(tmp_path / "chosen" / "team"), mode(tmp_path / "chosen" / "Projects")) == (0o755, 0o700, 0o755)
    assert not private.close(tmp_path / "own", True)


def test_a_link_in_place_of_a_folder_is_left_alone(tmp_path):
    (tmp_path / "far").mkdir(mode=0o755)
    (tmp_path / "far").chmod(0o755)
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "team").symlink_to(tmp_path / "far")
    private.close(tmp_path / "data", False)
    assert mode(tmp_path / "far") == 0o755
