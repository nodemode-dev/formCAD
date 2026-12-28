import sys
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import build_web  # noqa: E402
import notices  # noqa: E402
import notices_kernel_web  # noqa: E402


@pytest.fixture
def folder(tmp_path):
    for name, version in (("numpy", "2.2.5"), ("scipy", "1.14.1")):
        with zipfile.ZipFile(tmp_path / ("%s-%s-cp313-cp313-wasm32.whl" % (name, version)), "w") as wheel:
            wheel.writestr("%s-%s.dist-info/LICENSE.txt" % (name, version), "licence of " + name)
    return tmp_path


def test_the_notices_of_the_kernel_in_a_page_hold_every_licence_and_say_what_was_changed(folder):
    out = folder / notices_kernel_web.NAME
    notices_kernel_web.write(folder, out)
    text = out.read_text(encoding="utf-8")
    listed = {s.name: s for s in notices.parse(text)}
    assert set(listed) == {"opencascade-wasm", "cadquery-ocp-novtk-wasm", "pyodide", "numpy-wasm", "scipy-wasm"}
    assert "GNU LESSER GENERAL PUBLIC LICENSE" in text and "Mozilla Public License" in text and "licence of scipy" in text
    changed = dict(listed["opencascade-wasm"].files)["CHANGES.txt"]
    assert "V7_9_3" in changed and "linked statically" in changed
    assert listed["cadquery-ocp-novtk-wasm"].version in build_web.KERNEL_WHEEL[0]


def test_a_kernel_folder_without_licence_texts_stops_the_build(tmp_path):
    with pytest.raises(SystemExit, match="no wheel of numpy"):
        notices_kernel_web.write(tmp_path, tmp_path / "out.txt")
