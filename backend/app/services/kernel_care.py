"""What a person can do with the installed 3D kernel besides using it: see how big it is, stop a download, take it away."""

import shutil
from pathlib import Path

# Megabytes of release 8.0.1-2; a record that names its own sizes wins.
DOWNLOAD_MB = {"x86_64-unknown-linux-gnu": 182, "aarch64-apple-darwin": 159, "x86_64-apple-darwin": 173, "x86_64-pc-windows-msvc": 133}
DISK_MB = {"x86_64-unknown-linux-gnu": 685}


class Cancelled(Exception):
    pass


def sizes(rec: dict, triple: str) -> dict:
    own = (rec.get("sizes") or {}).get(triple) or {}
    return {"downloadMb": int(own.get("download_mb") or DOWNLOAD_MB.get(triple, 0)), "diskMb": int(own.get("disk_mb") or DISK_MB.get(triple, 0))}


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
    size = sum(p.lstat().st_size for p in root.rglob("*") if p.is_file() and not p.is_symlink())
    for path in list(root.iterdir()):
        shutil.rmtree(path) if path.is_dir() and not path.is_symlink() else path.unlink()
    return round(size / 1e6)
