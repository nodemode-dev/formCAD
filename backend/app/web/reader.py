"""The IFC reader of the browser edition starts inside the page, never as a program of its own."""


def frame(place):
    """The matrix of an axis placement; the page's build of the reader's library has no function of its own for it."""
    import numpy as np

    def unit(v, other):
        v = np.array(v.DirectionRatios if v is not None else other, dtype=float)
        v = np.append(v, [0.0] * (3 - len(v)))
        size = np.linalg.norm(v)
        return v / size if size > 0 else np.array(other, dtype=float)

    at = np.append(np.array(place.Location.Coordinates, dtype=float), [0.0, 0.0])[:3]
    z = unit(getattr(place, "Axis", None), (0.0, 0.0, 1.0))
    x = unit(getattr(place, "RefDirection", None), (1.0, 0.0, 0.0))
    x = x - z * (x @ z)
    if np.linalg.norm(x) < 1e-9:
        x = np.cross((0.0, 1.0, 0.0) if abs(z[1]) < 0.9 else (0.0, 0.0, 1.0), z)
    x = x / np.linalg.norm(x)
    m = np.eye(4)
    m[:3, 0], m[:3, 1], m[:3, 2], m[:3, 3] = x, np.cross(z, x), z, at
    return m


def begin(command: list, _name: str, timeout: float) -> tuple:
    from app.web.bim_inproc import InProcess

    try:
        import ifcopenshell.util.placement as placement

        if not hasattr(placement, "get_axis2placement"):
            placement.get_axis2placement = frame
    except ImportError:
        pass
    worker = InProcess(command)
    return worker, worker.call("hello", timeout=timeout)


def install() -> bool:
    from app.services import bim, kernel

    if bim.kernel is kernel:
        return False
    bim.kernel.started = begin
    return True
