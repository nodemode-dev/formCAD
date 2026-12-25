import subprocess
import sys
from pathlib import Path

import pytest

SETUP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SETUP))

import notices  # noqa: E402
import notices_system  # noqa: E402

TEXT = Path(notices.OUT).read_text(encoding="utf-8")
SECTIONS = {(s.kind, s.name): s for s in notices.parse(TEXT)}


@pytest.mark.parametrize("row", notices_system.rows(), ids=lambda row: row[0])
def test_the_notices_hold_the_table_entry_and_its_upstream_text(row):
    name, version, licence, source, files, note = row
    section = SECTIONS["runtime", name]
    assert (section.version, section.licence, section.source, section.note) == (version, licence, source, note)
    assert section.files == notices.Section("runtime", name, version, licence, source, files).files
    assert "depending on the system" in note


def test_an_entry_without_its_own_text_points_at_a_section_that_has_it():
    assert [row[0] for row in notices_system.rows() if not row[4]] == ["gcc-runtime", "openssl"]
    numpy = "\n".join(body for _name, body in SECTIONS["python", "numpy"].files)
    assert "GCC RUNTIME LIBRARY EXCEPTION" in numpy and "GNU GENERAL PUBLIC LICENSE" in numpy and "Name: libquadmath" in numpy
    cryptography = "\n".join(body for _name, body in SECTIONS["python", "cryptography"].files)
    assert "Apache License" in cryptography and "9. Accepting Warranty or Additional Liability" in cryptography


def test_every_stored_text_has_a_source_line():
    root = Path(notices_system.TEXTS)
    source = (root / "SOURCE.txt").read_text(encoding="utf-8")
    stored = sorted(p.relative_to(root).as_posix() for p in root.glob("*/*"))
    assert stored == sorted(line.strip().split(": ")[0] for line in source.splitlines() if line.startswith("  "))
    assert {name.split("/")[0] for name in stored} <= {row[0] for row in notices_system.LIBRARIES}


def test_a_missing_library_entry_fails_the_check(tmp_path):
    start = TEXT.index(f"{notices.RULE}\nruntime: sqlite 3\n")
    path = tmp_path / "notices.txt"
    path.write_text(TEXT[:start] + TEXT[TEXT.index(f"{notices.RULE}\n", start + 1):], encoding="utf-8")
    assert notices.check(str(path)) == ["runtime sqlite 3 ships but has no notice"]


def test_a_missing_python_licence_is_not_hidden_by_the_library_texts(tmp_path):
    start = TEXT.index(f"{notices.RULE}\nruntime: python ")
    path = tmp_path / "notices.txt"
    path.write_text(TEXT[:start] + TEXT[TEXT.index(f"{notices.RULE}\n", start + 1):], encoding="utf-8")
    assert "the Python runtime has no licence text" in notices.check(str(path))


def test_every_named_section_is_in_the_notices():
    kinds = {name: ("runtime" if name == "python" else "python") for name in notices_system.NAMED}
    assert all((kind, name) in SECTIONS for name, kind in kinds.items())


@pytest.mark.parametrize("name,section", [
    ("libssl.so.3", "openssl"), ("libcrypto.3.dylib", "openssl"), ("libcrypto-3.dll", "openssl"), ("libsqlite3.so.0", "sqlite"), ("sqlite3.dll", "sqlite"),
    ("libffi-8.dll", "libffi"), ("libexpat.so.1", "expat"), ("libbz2.so.1.0", "bzip2"), ("liblzma.5.dylib", "xz"), ("libmpdec.so.4", "mpdecimal"),
    ("libtinfo.so.6", "ncurses"), ("libncurses.6.dylib", "ncurses"), ("libedit.so.2", "libedit"), ("libuuid.so.1", "libuuid"), ("libz.so.1", "zlib"),
    ("libgomp-e985bcbb.so.1.0.0", "gcc-runtime"), ("VCRUNTIME140_1.dll", "microsoft-runtime"), ("libpython3.12.so.1.0", "python"),
    ("libscipy_openblas64_-f48b354e.so", "numpy"), ("libzstd.so.1", None), ("libtcl8.6.so", None)])
def test_a_library_file_is_matched_to_its_notice(name, section):
    assert notices_system.notice_of(name) == section


def test_a_library_without_a_notice_is_a_warning_for_the_engine_only(tmp_path):
    inner = tmp_path / "_internal"
    inner.mkdir()
    for name in ("libz.so.1", "libtcl8.6.so", "_ssl.cpython-312-darwin.so", "libthing.abi3.so", "notes.txt"):
        (inner / name).write_bytes(b"x" * 8)
    run = [sys.executable, "-I", str(SETUP / "check_frozen.py"), str(tmp_path)]
    engine = subprocess.run([*run, "--engine"], capture_output=True, text=True, timeout=60)
    assert engine.returncode == 0 and "warning" in engine.stderr
    assert [line.strip() for line in engine.stderr.splitlines()[1:]] == [str(Path("_internal") / "libtcl8.6.so")]
    worker = subprocess.run(run, capture_output=True, text=True, timeout=60)
    assert worker.returncode == 0 and worker.stderr == ""
