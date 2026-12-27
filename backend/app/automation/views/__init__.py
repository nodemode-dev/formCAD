import importlib

MODULES = ("find", "picture", "read", "render3d", "window", "bodies", "features", "assembly", "topology", "checks", "changes", "bim", "services", "knowledge", "team")


def tools() -> list:
    out = []
    for name in MODULES:
        out += importlib.import_module("app.automation.views." + name).tools()
    return importlib.import_module("app.automation.views.more").extend(out)
