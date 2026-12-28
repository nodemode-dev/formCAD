"""What a person can do with the installed 3D kernel, the mesher and the BIM worker besides using them: see how big they are, stop a download, take them away."""

import shutil
from pathlib import Path

# Megabytes of the kernel 8.0.1-4, the BIM worker 0.9.0-4 and the mesher 6.2.2608-3; a record that names its own sizes wins.
DOWNLOAD_MB = {
    "kernel": {"x86_64-unknown-linux-gnu": 177, "aarch64-apple-darwin": 157, "x86_64-apple-darwin": 171, "x86_64-pc-windows-msvc": 131},
    "bim": {"x86_64-unknown-linux-gnu": 103, "aarch64-apple-darwin": 99, "x86_64-apple-darwin": 106, "x86_64-pc-windows-msvc": 72},
    "mesher": {"x86_64-unknown-linux-gnu": 73, "aarch64-apple-darwin": 63, "x86_64-apple-darwin": 71, "x86_64-pc-windows-msvc": 63},
}
DISK_MB = {"kernel": {"x86_64-unknown-linux-gnu": 673}}


class Cancelled(Exception):
    pass


def sizes(rec: dict, triple: str, worker: str = "kernel") -> dict:
    own = (rec.get("sizes") or {}).get(triple) or {}
    return {"downloadMb": int(own.get("download_mb") or DOWNLOAD_MB[worker].get(triple, 0)), "diskMb": int(own.get("disk_mb") or DISK_MB.get(worker, {}).get(triple, 0))}


def weight(root: Path) -> int:
    """Megabytes that a folder takes."""
    return round(sum(p.lstat().st_size for p in root.rglob("*") if p.is_file() and not p.is_symlink()) / 1e6) if root.is_dir() else 0


def leftovers(root: Path) -> None:
    """Folders of an install that was ended from outside."""
    if root.is_dir():
        for path in root.iterdir():
            if path.is_dir() and path.name.startswith(".p-"):
                shutil.rmtree(path, ignore_errors=True)


def take_away(root: Path) -> int:
    """Removes every installed release and all that belongs to a download. Gives the megabytes that came free."""
    if not root.is_dir():
        return 0
    size = weight(root)
    for path in list(root.iterdir()):
        shutil.rmtree(path) if path.is_dir() and not path.is_symlink() else path.unlink()
    return size
