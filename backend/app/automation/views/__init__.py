import importlib

MODULES = ("read",)


def tools() -> list:
    out = []
    for name in MODULES:
        out += importlib.import_module("app.automation.views." + name).tools()
    return out
