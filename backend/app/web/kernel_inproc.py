import json
import sys
import types

NAMES = {
    "Array1_double": ("TColStd", "TColStd_Array1OfReal"),
    "Array1_int": ("TColStd", "TColStd_Array1OfInteger"),
    "Array2_double": ("TColStd", "TColStd_Array2OfReal"),
    "HArray1_double": ("TColStd", "TColStd_HArray1OfReal"),
    "HArray1_bool": ("TColStd", "TColStd_HArray1OfBoolean"),
    "Array1_gp_Pnt": ("TColgp", "TColgp_Array1OfPnt"),
    "Array1_gp_Pnt2d": ("TColgp", "TColgp_Array1OfPnt2d"),
    "Array1_gp_Vec": ("TColgp", "TColgp_Array1OfVec"),
    "Array2_gp_Pnt": ("TColgp", "TColgp_Array2OfPnt"),
    "HArray1_gp_Pnt": ("TColgp", "TColgp_HArray1OfPnt"),
    "List_TopoDS_Shape": ("TopTools", "TopTools_ListOfShape"),
    "HSequence_TopoDS_Shape": ("TopTools", "TopTools_HSequenceOfShape"),
    "IndexedDataMap_TopoDS_Shape_List_TopoDS_Shape_TopTools_ShapeMapHasher": ("TopTools", "TopTools_IndexedDataMapOfShapeListOfShape"),
    "IndexedMap_TopoDS_Shape_TopTools_ShapeMapHasher": ("TopTools", "TopTools_IndexedMapOfShape"),
    "Sequence_TDF_Label": ("TDF", "TDF_LabelSequence"),
}


def bounds_getters() -> None:
    from OCP.Bnd import Bnd_Box

    if hasattr(Bnd_Box, "GetXMin"):
        return
    for i, name in enumerate(("GetXMin", "GetYMin", "GetZMin", "GetXMax", "GetYMax", "GetZMax")):
        setattr(Bnd_Box, name, lambda self, i=i: self.Get()[i])


def collections_module() -> None:
    import importlib

    import OCP

    bounds_getters()
    try:
        importlib.import_module("OCP.collections")
        return
    except ImportError:
        pass
    mod = types.ModuleType("OCP.collections")

    def __getattr__(name: str):
        if name not in NAMES:
            raise AttributeError(name)
        pkg, cls = NAMES[name]
        value = getattr(importlib.import_module("OCP." + pkg), cls)
        setattr(mod, name, value)
        return value

    mod.__getattr__ = __getattr__
    sys.modules["OCP.collections"] = mod
    OCP.collections = mod


class InProcess:
    def __init__(self, command: list) -> None:
        folder = command[0].split(":", 1)[1].rsplit("/", 1)[0]
        if folder not in sys.path:
            sys.path.insert(0, folder)
        collections_module()
        import formcad_kernel

        formcad_kernel.load_operations()
        self.methods = formcad_kernel.METHODS

    def alive(self) -> bool:
        return True

    def call(self, method: str, params: dict | None = None, timeout: float = 30.0):
        from app.services.kernel import KernelError

        handler = self.methods.get(method)
        if handler is None:
            raise KernelError(f"Unknown method {method}.")
        try:
            result = handler(json.loads(json.dumps(params or {})))
        except Exception as err:
            raise KernelError(str(err)) from err
        return json.loads(json.dumps(result))

    def stop(self) -> None:
        pass
