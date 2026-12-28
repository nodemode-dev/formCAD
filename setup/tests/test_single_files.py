import os
import struct
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "single_files.py"


def library(needed=(), search=""):
    """A 64-bit ELF file with nothing but the names it needs and the folders it searches."""
    text, rows = b"\0", []
    for tag, value in [(1, name) for name in needed] + ([(29, search)] if search else []):
        rows.append((tag, len(text)))
        text += value.encode() + b"\0"
    start = 64 + 2 * 56
    rows += [(5, start), (0, 0)]
    dynamic = b"".join(struct.pack("<qQ", *row) for row in rows)
    end = start + len(text) + len(dynamic)
    head = struct.pack("<16sHHIQQQIHHHHHH", b"\x7fELF\x02\x01\x01", 3, 62, 1, 0, 64, 0, 0, 64, 56, 2, 64, 0, 0)
    head += struct.pack("<IIQQQQQQ", 1, 4, 0, 0, 0, end, end, 4096) + struct.pack("<IIQQQQQQ", 2, 6, start + len(text), start + len(text), start + len(text), len(dynamic), len(dynamic), 8)
    return head + text + dynamic


@pytest.mark.skipif(sys.platform == "win32", reason="the links exist in Linux builds only")
def test_a_file_in_a_package_folder_ships_once_and_a_link_that_is_needed_stays(tmp_path):
    root = tmp_path / "_internal"
    files = {
        "scipy.libs/libblas.so": library(),
        "scipy/linalg.so": library(["libblas.so", "libc.so.6"], "$ORIGIN/../scipy.libs"),
        "mujoco/libmujoco.so": library(),
        "mujoco/plugin/libsensor.so": library(["libmujoco.so"], "/build/lib"),
        "other.libs/liblost.so": library(),
        "other/user.so": library(["liblost.so"]),
        "libssl.so.3": library(),
    }
    for name, body in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_bytes(body)
    for name in ("scipy.libs/libblas.so", "mujoco/libmujoco.so", "other.libs/liblost.so"):
        os.symlink(name, root / name.rsplit("/", 1)[1])
    os.symlink("libssl.so.3", root / "libssl.so")
    done = subprocess.run([sys.executable, "-I", str(SCRIPT), str(root)], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0 and "2 links" in done.stdout, done.stdout + done.stderr
    left = {p.name for p in root.iterdir() if p.is_symlink()}
    assert left == {"liblost.so", "libssl.so"}
    assert all((root / name).read_bytes() == body for name, body in files.items())
