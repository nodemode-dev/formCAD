"""Results that older releases of the 3D kernel give wrongly without a word. Each is put right here or refused."""

from app.services import kernel

GAP = 1e-3
MIRROR = "The installed 3D kernel is older than this feature: without Merge it would lose the original body. Turn Merge on, or install the newer kernel from Preferences."


class TooOld(kernel.KernelError):
    pass


def apart(a, b) -> bool:
    return bool(a and b) and any(a[i] > b[i + 3] + GAP or b[i] > a[i + 3] + GAP for i in range(3))


def mirror(params: dict, result: dict, timeout: float) -> dict:
    """Release 8.0.1 gives back the copy alone. Merging two bodies that do not touch keeps both as they are."""
    if params.get("mode") != "body" or params.get("merge") or not result.get("ok", True):
        return result
    inputs = (result.get("history") or {}).get("inputs") or []
    if any(row.get("role") == "base" for row in inputs):
        return result
    source = kernel.call("shape_summary", {"id": params["id"]}, timeout)["summary"]
    copy = result.get("summary") or {}
    kernel.call("shape_free", {"ids": [result["id"]]}, 10.0)
    if not apart(source.get("bbox"), copy.get("bbox")):
        raise TooOld(MIRROR)
    both = kernel.call("feature_mirror", {**params, "merge": True}, timeout)
    if both.get("ok", True) and (both.get("summary") or {}).get("solids") != source["solids"] + copy.get("solids", 0):
        raise TooOld(MIRROR)
    return both


CHECKS = {"feature_mirror": mirror}


def checked(method: str, params: dict | None, result, timeout: float):
    check = CHECKS.get(method)
    return check(params or {}, result, timeout) if check and isinstance(result, dict) else result
