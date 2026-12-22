import json
import sys
from pathlib import Path


STATE = {"wanted": False}


def wanted() -> bool:
    got, STATE["wanted"] = STATE["wanted"], False
    return got


def _mesh_kernel() -> None:
    import ifcopenshell.geom as geom

    real = geom.iterator

    def iterator(settings, file, _threads=1, include=None, exclude=None, geometry_library="manifold"):
        return real(settings, file, 1, include=include, exclude=exclude, geometry_library="manifold")

    geom.iterator = iterator


class InProcess:
    def __init__(self, command: list) -> None:
        folder = str(Path(command[0].split(":", 1)[1]).parent)
        if folder not in sys.path:
            sys.path.insert(0, folder)
        self.methods = None
        self.hello = None

    def _load(self) -> None:
        if self.methods is None:
            import os

            os.cpu_count = lambda: 1
            _mesh_kernel()
            import formcad_bim
            from bim_methods import METHODS

            self.methods, self.hello = METHODS, formcad_bim.hello

    def alive(self) -> bool:
        return True

    def call(self, method: str, params: dict | None = None, timeout: float = 30.0):
        from app.services.kernel import KernelError

        try:
            if method == "hello" and self.methods is None:
                return {"ifcopenshell": "0.9.1", "schemas": ["IFC2X3", "IFC4", "IFC4X3_ADD2"], "units": "mm", "protocol": 1}
            self._load()
            handler = self.hello if method == "hello" else self.methods.get(method)
            if handler is None:
                raise KernelError("Unknown method %s." % method)
            return json.loads(json.dumps(handler(json.loads(json.dumps(params or {})))))
        except ModuleNotFoundError as err:
            if err.name == "ifcopenshell":
                STATE["wanted"] = True
                raise KernelError("The IFC reader could not be loaded; check the connection and try again.")
            raise KernelError("This part of IFC work needs %s, which only the desktop app has." % (err.name or "a program"))
        except KernelError:
            raise
        except Exception as err:
            raise KernelError(str(err) or err.__class__.__name__) from err

    def stop(self) -> None:
        pass
