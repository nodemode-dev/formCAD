import subprocess
import sys
from pathlib import Path

from conftest import STAND_IN_HOME

REPO = Path(__file__).resolve().parents[2]


def _inside(path: Path) -> bool:
    resolved = Path(path).resolve()
    return resolved == STAND_IN_HOME or STAND_IN_HOME in resolved.parents


def test_a_script_started_by_these_tests_resolves_its_data_folders_inside_the_temporary_home():
    code = "from app.core import config; print(config.platform_data_dir()); print(config.data_dir())"
    out = subprocess.run([sys.executable, "-c", code], cwd=REPO / "backend", capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    platform_folder, data_folder = out.stdout.strip().splitlines()
    assert _inside(Path(platform_folder))
    assert _inside(Path(data_folder))
