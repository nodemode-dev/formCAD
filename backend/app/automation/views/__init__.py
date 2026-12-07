import importlib

MODULES = ("read", "render3d")


def tools() -> list:
    out = []
    for name in MODULES:
        out += importlib.import_module("app.automation.views." + name).tools()
    return out
