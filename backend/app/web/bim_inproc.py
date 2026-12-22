import json
import os
import sys
from pathlib import Path

MISSING = "The IFC reader did not start in this visit. Reload the page to try again."
STATE = {"ready": False}


def warm() -> bool:
    """Meshes one small box. The reader's geometry library only works beside the page's own when it is the first of the two to run."""
    try:
        os.cpu_count = lambda: 1
        import ifcopenshell
        import ifcopenshell.geom
        import ifcopenshell.guid

        f = ifcopenshell.file(schema="IFC4")
        add = f.create_entity
        axis = add("IfcAxis2Placement3D", add("IfcCartesianPoint", (0.0, 0.0, 0.0)))
        space = add("IfcGeometricRepresentationContext", None, "Model", 3, 1e-5, axis)
        units = add("IfcUnitAssignment", [add("IfcSIUnit", None, "LENGTHUNIT", None, "METRE")])
        add("IfcProject", ifcopenshell.guid.new(), RepresentationContexts=[space], UnitsInContext=units)
        area = add("IfcRectangleProfileDef", "AREA", None, add("IfcAxis2Placement2D", add("IfcCartesianPoint", (0.0, 0.0))), 1.0, 1.0)
        solid = add("IfcExtrudedAreaSolid", area, axis, add("IfcDirection", (0.0, 0.0, 1.0)), 1.0)
        body = add("IfcProductDefinitionShape", None, None, [add("IfcShapeRepresentation", space, "Body", "SweptSolid", [solid])])
        item = add("IfcBuildingElementProxy", ifcopenshell.guid.new(), ObjectPlacement=add("IfcLocalPlacement", None, axis), Representation=body)
        shape = ifcopenshell.geom.create_shape(ifcopenshell.geom.settings(), item, geometry_library="opencascade")
        STATE["ready"] = len(shape.geometry.faces) == 36
    except Exception:
        STATE["ready"] = False
    return STATE["ready"]


class InProcess:
    def __init__(self, command: list) -> None:
        folder = str(Path(command[0].split(":", 1)[1]).parent)
        if folder not in sys.path:
            sys.path.insert(0, folder)
        self.methods = None
        self.hello = None

    def _load(self) -> None:
        if self.methods is None:
            import formcad_bim
            from bim_methods import METHODS

            self.methods, self.hello = METHODS, formcad_bim.hello

    def alive(self) -> bool:
        return True

    def call(self, method: str, params: dict | None = None, timeout: float = 30.0):
        from app.services.kernel import KernelError

        if not STATE["ready"]:
            raise KernelError(MISSING)
        try:
            self._load()
            handler = self.hello if method == "hello" else self.methods.get(method)
            if handler is None:
                raise KernelError("Unknown method %s." % method)
            return json.loads(json.dumps(handler(json.loads(json.dumps(params or {})))))
        except ModuleNotFoundError as err:
            raise KernelError("This part of IFC work needs %s, which only the desktop app has." % (err.name or "a program"))
        except KernelError:
            raise
        except Exception as err:
            raise KernelError(str(err) or err.__class__.__name__) from err

    def stop(self) -> None:
        pass
