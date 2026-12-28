"""The folder FormCAD keeps its own data in belongs to one person: drawings, copies, tokens and the team's history lie in it."""
import os
import stat
from pathlib import Path

INNER = ("Autosave", "secrets", "team", "vaults", "Logs")


def close(folder: Path, own: bool) -> bool:
    """Takes away what other accounts of the computer may do in it. A folder that someone chose themselves keeps its rights; only the inner folders are closed."""
    if os.name == "nt" or not hasattr(os, "getuid"):
        return False
    done = False
    for path in [folder] if own else [folder / n for n in INNER]:
        try:
            st = os.lstat(path)
            if stat.S_ISDIR(st.st_mode) and st.st_uid == os.getuid() and st.st_mode & 0o077:
                os.chmod(path, stat.S_IMODE(st.st_mode) & 0o700)
                done = True
        except OSError:
            continue
    return done
