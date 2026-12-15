import importlib.abc
import importlib.machinery
import importlib.util
import logging
import os
import socket
import sys
import threading
import time
import types
from pathlib import Path

START_LIMIT = 120.0
NOT_ON_ANDROID = ("scipy", "skfem", "pyclipper", "manifold3d", "uharfbuzz", "fast_simplification", "mujoco")
_HELD: dict = {}


class NotOnAndroid(RuntimeError):
    pass


def available(name: str) -> bool:
    top = name.split(".", 1)[0]
    module = sys.modules.get(top)
    if module is not None:
        return not getattr(module, "__formcad_missing__", False)
    return importlib.util.find_spec(top) is not None


def _refuse(package: str):
    raise NotOnAndroid(f"Not available on Android: this feature needs {package}, which has no Android build in FormCAD.")


class _Missing:
    def __init__(self, package: str, name: str) -> None:
        self._package, self._name = package, name

    def __getattr__(self, attr: str):
        if attr.startswith("__") and attr.endswith("__"):
            raise AttributeError(attr)
        return _Missing(self._package, f"{self._name}.{attr}")

    def __call__(self, *args, **kwargs):
        _refuse(self._package)

    def __mro_entries__(self, bases):
        return (object,)

    def __repr__(self) -> str:
        return f"<{self._name}: not available on Android>"


class _MissingModule(types.ModuleType):
    __formcad_missing__ = True

    def __getattr__(self, attr: str):
        if attr.startswith("__") and attr.endswith("__"):
            raise AttributeError(attr)
        return _Missing(self.__name__.split(".", 1)[0], f"{self.__name__}.{attr}")


class _Stand(importlib.abc.MetaPathFinder, importlib.abc.Loader):
    def find_spec(self, fullname, path=None, target=None):
        top = fullname.split(".", 1)[0]
        if top not in NOT_ON_ANDROID:
            return None
        loaded = sys.modules.get(top)
        if loaded is not None and not getattr(loaded, "__formcad_missing__", False):
            return None
        return importlib.machinery.ModuleSpec(fullname, self, is_package=True)

    def create_module(self, spec):
        module = _MissingModule(spec.name)
        module.__path__ = []
        return module

    def exec_module(self, module) -> None:
        return None


def _stand_in() -> None:
    if not any(isinstance(finder, _Stand) for finder in sys.meta_path):
        sys.meta_path.append(_Stand())


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def _environment(home: str, dist: str, notices: str, port: int) -> Path:
    data = Path(home) / "FormCAD"
    data.mkdir(parents=True, exist_ok=True)
    os.environ["HOME"] = home
    os.environ["FORMCAD_DATA_DIR"] = str(data)
    os.environ["FORMCAD_PORT"] = str(port)
    os.environ["FORMCAD_PLATFORM"] = "android"
    os.environ["FORMCAD_DESKTOP"] = "1"
    os.environ["FORMCAD_WINDOW_KEY_STDOUT"] = "1"
    if dist and os.path.isfile(os.path.join(dist, "index.html")):
        os.environ["FORMCAD_DIST"] = dist
    if notices and os.path.isfile(notices):
        os.environ["FORMCAD_NOTICES"] = notices
    return data


def _workers(native: str) -> None:
    for env, name in (("FORMCAD_KERNEL", "libformcad_kernel.so"), ("FORMCAD_MESHER", "libformcad_mesher.so")):
        program = Path(native) / name if native else None
        if program is not None and program.is_file():
            os.environ[env] = str(program)


def start(home: str, dist: str, notices: str, native: str = "") -> str:
    if _HELD.get("address"):
        return _HELD["address"]
    here = Path(__file__).resolve().parent
    port = _free_port()
    data = _environment(home, dist or str(here / "formcad_dist"), notices or str(here / "THIRD-PARTY-NOTICES.txt"), port)
    _workers(native)
    _stand_in()

    import uvicorn

    from fastapi.responses import JSONResponse

    from app.core import guard, window_key
    from app.main import app

    async def refused(_request, err: NotOnAndroid):
        return JSONResponse({"detail": str(err)}, status_code=501)

    app.add_exception_handler(NotOnAndroid, refused)
    log = logging.getLogger("formcad")
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, loop="asyncio", http="h11", ws="wsproto",
                                           lifespan="on", log_level="info", access_log=False))
    failure: list[BaseException] = []

    def serve() -> None:
        try:
            server.run()
        except BaseException as err:
            failure.append(err)
            log.exception("the engine stopped on an error")

    thread = threading.Thread(target=serve, name="formcad-engine", daemon=True)
    thread.start()
    deadline = time.monotonic() + START_LIMIT
    while not server.started:
        if failure or not thread.is_alive():
            raise RuntimeError(f"the engine stopped before it served: {failure[0] if failure else 'no reason given'}")
        if time.monotonic() > deadline:
            raise RuntimeError(f"the engine did not start within {int(START_LIMIT)} seconds")
        time.sleep(0.05)
    log.info("android engine serving on 127.0.0.1:%s with data in %s", port, data)
    _HELD.update(server=server, thread=thread, address=f"http://127.0.0.1:{port}\n{window_key.KEY}\n{guard.TOKEN}")
    return _HELD["address"]


def stop() -> None:
    server = _HELD.get("server")
    if server is not None:
        server.should_exit = True
