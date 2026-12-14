import importlib

from app.interchange.dwgcodec.dual import REGISTRY, Codec, codes

TYPE_MODULES = ("ents_geom", "ents_text", "ents_other", "tables", "objects")
FAILED: dict = {}


def load_types() -> dict:
    for name in TYPE_MODULES:
        try:
            importlib.import_module("app.interchange.dwgcodec." + name)
        except Exception as err:
            FAILED[name] = "%s: %s" % (err.__class__.__name__, err)
    return REGISTRY


load_types()

__all__ = ["REGISTRY", "Codec", "codes", "load_types"]
