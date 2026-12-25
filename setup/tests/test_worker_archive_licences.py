import json
import subprocess
import sys
from pathlib import Path

import pytest

HOME = Path(__file__).resolve().parents[2] / "release" / "formCAD-binaries"
LINUX = "x86_64-unknown-linux-gnu"
WORKERS = {"kernel": ("occt-licence.json", "8.0.1-3"), "mesher": ("mesher-licence.json", "6.2.2608-2"), "bim": ("bim-licence.json", "0.9.0-2")}
READLINE = "_internal/python3.12/lib-dynload/readline.cpython-312-x86_64-linux-gnu.so"


def tool(name, *args):
    return subprocess.run([sys.executable, "-I", str(HOME / "tools" / name), *map(str, args)], capture_output=True, text=True, timeout=60)


@pytest.mark.parametrize("kind", WORKERS)
def test_a_worker_with_gnu_readline_is_refused_and_one_without_it_is_recorded(tmp_path, kind):
    name, release = WORKERS[kind]
    record, stage = tmp_path / name, tmp_path / "stage"
    published = (HOME / "records" / name).read_bytes()
    record.write_bytes(published)
    (stage / READLINE).parent.mkdir(parents=True)
    (stage / f"formcad-{kind}").write_text("program", encoding="utf-8")
    (stage / "_internal" / "readline.pyi").write_text("a type stub, not a library", encoding="utf-8")
    bad = [stage / "_internal" / "libreadline.so.8", stage / READLINE]
    for path in bad:
        path.write_text("library", encoding="utf-8")
    where = ("--kind", kind, "--stage", stage, "--release", release, "--triple", LINUX)
    assert tool("stage_notices.py", *where).returncode == 0
    refused = tool("update_record.py", *where, "--record", record)
    assert refused.returncode != 0 and "_internal/libreadline.so.8" in refused.stderr and READLINE in refused.stderr
    assert record.read_bytes() == published
    for path in bad:
        path.unlink()
    done = tool("update_record.py", *where, "--record", record)
    assert done.returncode == 0, done.stderr
    made = json.loads(record.read_text(encoding="utf-8"))
    assert made["release"] == release and not [e for e in made["targets"][LINUX]["files"] if "readline" in e["path"] and e["path"].endswith(".so")]


@pytest.mark.parametrize("kind", ("kernel", "mesher"))
def test_a_worker_archive_names_the_licence_and_source_of_every_library(tmp_path, kind):
    record = json.loads((HOME / "records" / WORKERS[kind][0]).read_text(encoding="utf-8"))
    left_out = {"libreadline.so.8", "libtk8.6.so", "libtcl8.6.so", "libXft.so.2", "libXss.so.1", "libXrender.so.1", "libXext.so.6"}
    for triple, target in record["targets"].items():
        stage, libraries = tmp_path / triple, []
        for entry in target["files"]:
            name = entry["path"].rsplit("/", 1)[-1]
            if name.endswith((".dll", ".dylib", ".pyd", ".so")) or ".so." in name:
                if name not in left_out or (kind == "mesher" and name == "libXext.so.6"):
                    libraries.append(entry["path"])
                    (stage / entry["path"]).parent.mkdir(parents=True, exist_ok=True)
                    (stage / entry["path"]).touch()
        said = tool("stage_notices.py", "--strict", "--kind", kind, "--stage", stage, "--release", WORKERS[kind][1], "--triple", triple)
        assert said.returncode == 0, said.stderr
        listed = (stage / "SHARED-LIBRARIES.txt").read_text(encoding="utf-8").splitlines()
        assert len(libraries) > 100 and not {"  " + path for path in libraries} - set(listed)
        assert (stage / f"{kind.upper()}-LIBRARIES-LICENCES.txt").stat().st_size > 100000


def test_the_next_kernel_and_mesher_name_the_source_of_libraw_freeimage_and_libquadmath(tmp_path):
    wanted = {"kernel": ("LibRaw-0.19.5-6.el8_10.src.rpm", "LibRaw-0.22.2.tar.gz", "freeimage-3.17.0-5.el8.src.rpm", "FreeImage3180.zip", "gcc-8.5.0-28.el8_10.alma.1.src.rpm"), "mesher": ("gcc-8.5.0-28.el8_10.alma.1.src.rpm",)}
    for kind, names in wanted.items():
        record, stage = tmp_path / WORKERS[kind][0], tmp_path / kind
        record.write_bytes((HOME / "records" / WORKERS[kind][0]).read_bytes())
        before = {i["url"]: i["sha256"] for i in json.loads(record.read_text(encoding="utf-8"))["source"]["upstream"]}
        (stage / "_internal").mkdir(parents=True)
        (stage / f"formcad-{kind}").write_text("program", encoding="utf-8")
        where = ("--kind", kind, "--stage", stage, "--release", WORKERS[kind][1], "--triple", LINUX)
        assert tool("stage_notices.py", *where).returncode == 0
        done = tool("update_record.py", *where, "--record", record)
        assert done.returncode == 0, done.stderr
        pins = {i["url"]: i["sha256"] for i in json.loads(record.read_text(encoding="utf-8"))["source"]["upstream"]}
        assert before.items() <= pins.items()
        assert all(any(url.endswith("/" + name) and len(sha) == 64 for url, sha in pins.items() if sha) for name in names)
    notice = " ".join((tmp_path / "kernel" / "THIRD-PARTY-NOTICES.txt").read_text(encoding="utf-8").split())
    assert "uses the FreeImage library" in notice and "under the FreeImage Public License, version 1.0" in notice
    assert "source code of FreeImage is available under the terms of that licence" in notice
