import os
import subprocess
import sys

import pytest

BLOCK = "3 of 5"


@pytest.mark.skipif(sys.platform == "win32", reason="the script is for bash")
@pytest.mark.parametrize("switch, packed", [({}, False), ({"FORMCAD_ANDROID_3D": "0"}, False), ({"FORMCAD_ANDROID_2D": "0"}, False), ({"FORMCAD_ANDROID_3D": "1"}, True)])
def test_the_package_leaves_the_kernel_out_unless_it_is_asked_for(repo, tmp_path, switch, packed):
    text = (repo / "setup" / "build_android").read_text(encoding="utf-8")
    step = text[text.index('say "%s' % BLOCK):text.index('say "4 of 5')]
    for name in ("backend/app", "frontend/dist", "setup"):
        (tmp_path / name).mkdir(parents=True)
    (tmp_path / "backend/formcad_android.py").write_text("")
    (tmp_path / "frontend/dist/index.html").write_text("page")
    (tmp_path / "setup/build_kernel_web.py").write_text("import sys, pathlib\nout = pathlib.Path(sys.argv[sys.argv.index('--out') + 1]) / 'kernel-web'\nout.mkdir()\n(out / 'kernel-manifest.json').write_text('{}')\n")
    stage = tmp_path / "staged"
    (stage / "venv/bin").mkdir(parents=True)
    (stage / "venv/bin/python").symlink_to(sys.executable)
    (stage / "python").mkdir()
    if not packed:
        (stage / "python/formcad_dist/kernel-web").mkdir(parents=True)
    env = {k: v for k, v in os.environ.items() if not k.startswith("FORMCAD_ANDROID")}
    subprocess.run(["bash", "-c", "set -euo pipefail\nsay() { :; }\nSTAGE=%s\n%s" % (stage, step)], cwd=tmp_path, env={**env, **switch}, check=True, timeout=30)
    dist = stage / "python/formcad_dist"
    assert (dist / "index.html").is_file()
    assert (dist / "kernel-web").exists() is packed
