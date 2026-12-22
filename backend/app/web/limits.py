import os
from pathlib import Path

TOGETHER = "Working together needs the desktop app: a browser page cannot reach a team server. You can open, edit and save this file here."
HOSTING = "Hosting a team server needs the desktop app."


class Stand:
    def __init__(self, real, **own):
        self._real = real
        self.__dict__.update(own)

    def __getattr__(self, name):
        return getattr(self._real, name)


def apply(bim_script: str = "") -> None:
    from app.core import config
    from app.perform import energy_tools
    from app.services import bim, dwgtools, kernel, mesher
    from app.team import host, live, wire

    seen = Stand(config, is_android=lambda: True, DESKTOP_ONLY="{name} runs in the desktop app only; a browser tab cannot start it.")
    for module in (mesher, dwgtools, energy_tools):
        module.config = seen
    if bim_script and Path(bim_script).is_file():
        from app.web.bim_inproc import InProcess

        bim.resolve = lambda: (["inprocess:" + bim_script], bim_script, "browser")
        bim.kernel = Stand(kernel, Worker=InProcess)
        bim.record = lambda: {"licence": "LGPL-3.0-or-later"}
    else:
        bim.config = seen

    def alone(*_args, **_kw):
        raise wire.TeamError(TOGETHER, 501)

    def not_here(*_args, **_kw):
        raise ValueError(HOSTING)

    wire.enter = wire.request = live.share = live.open_shared = alone
    host.start = not_here
    live.resume = _unlink


def _unlink(doc) -> None:
    doc.drawing.header.pop("TEAM", None)


def tidy(folder) -> int:
    n = 0
    try:
        names = os.listdir(folder)
    except OSError:
        return 0
    for name in names:
        if name.endswith(".lock"):
            try:
                os.unlink(os.path.join(folder, name))
                n += 1
            except OSError:
                pass
    return n
