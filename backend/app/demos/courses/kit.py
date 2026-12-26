import inspect
import os
import re
import time
import typing
from dataclasses import dataclass, field

from fastapi import HTTPException
from fastapi.params import Param
from pydantic import BaseModel

from app.demos.courses import written

FILE = re.compile(r"((?:[A-Za-z]:[\\/]|/)[^\n\"<>|*?]*?\.[A-Za-z0-9]{2,6})(?=$|[\s·,;:)]|\.(?:\s|$))")


class LessonError(Exception):
    pass


@dataclass(frozen=True)
class Step:
    title: str
    text: str
    done: typing.Callable
    do: typing.Callable
    keys: tuple = ()
    tool: str = ""
    path: tuple = ()
    mark: typing.Callable | None = None
    writes: bool = False


@dataclass(frozen=True)
class Lesson:
    id: str
    title: str
    line: str
    steps: tuple
    template: str = "drawing-mm-a3"
    name: str = "Lesson"
    vars: dict = field(default_factory=dict)
    view: dict | None = None
    setup: typing.Callable | None = None
    kernel: bool = False
    area: str = ""


@dataclass(frozen=True)
class Course:
    id: str
    title: str
    line: str
    end: str
    lessons: tuple


def _bodies(ann) -> bool:
    return isinstance(ann, type) and issubclass(ann, BaseModel)


def _args(endpoint, path: dict, body, query: dict) -> dict:
    hints = typing.get_type_hints(endpoint)
    out = {}
    for name, p in inspect.signature(endpoint).parameters.items():
        ann = hints.get(name)
        if name in path:
            out[name] = ann(path[name]) if ann in (int, float) else path[name]
        elif _bodies(ann):
            out[name] = ann(**(body or {}))
        elif name in query:
            out[name] = query[name]
        elif ann is dict or typing.get_origin(ann) is dict:
            out[name] = body or {}
        elif p.default is inspect.Parameter.empty:
            raise LessonError("%s needs %s." % (endpoint.__name__, name))
        else:
            out[name] = p.default.get_default() if isinstance(p.default, Param) else p.default
    return out


def _routes(found):
    for r in found:
        if hasattr(r, "endpoint") and getattr(r, "methods", None):
            yield r
        elif hasattr(r, "effective_route_contexts"):
            yield from r.effective_route_contexts()


def route(method: str, url: str):
    from app.main import app

    for r in _routes(app.routes):
        if method in (r.methods or ()):
            m = r.path_regex.match(url)
            if m:
                return r.endpoint, m.groupdict()
    raise LessonError("There is no %s %s." % (method, url))


class Desk:
    """One document as the steps of a lesson see it: they look at it and change it through the same doors as the window."""

    def __init__(self, doc, made=(), mark: dict | None = None):
        self.doc = doc
        self.id = doc.id
        self.said = list(made)
        self.mark = mark or {}
        written.watch()

    def call(self, method: str, tail: str, body=None, **query):
        endpoint, path = route(method, "/api/docs/%s%s" % (self.id, tail))
        try:
            return endpoint(**_args(endpoint, path, body, query))
        except HTTPException as err:
            raise LessonError(str(err.detail))

    def get(self, tail: str, **query):
        return self.call("GET", tail, None, **query)

    def post(self, tail: str, body=None):
        got = self.call("POST", tail, body)
        return got.get("result", got) if isinstance(got, dict) else got

    def patch(self, tail: str, body=None):
        got = self.call("PATCH", tail, body)
        return got.get("result", got) if isinstance(got, dict) else got

    def cmd(self, name: str, /, **args):
        from app.automation import ops

        got = ops.execute(self.doc, name, args)
        if not got["ok"]:
            raise LessonError(got["error"] or "%s did not finish." % name.upper())
        return got.get("result")

    def run(self, name: str, /, *inputs):
        return self.cmd(name, inputs=[str(i) for i in inputs])

    def ents(self, *kinds, space: str = "model") -> list:
        with self.doc.lock:
            return [e for e in self.doc.drawing.entities(space) if not kinds or e.kind in kinds]

    @property
    def space(self) -> str:
        return self.doc.current_space

    def features(self, *types) -> list:
        with self.doc.lock:
            rows = self.get("/part").get("features") or []
        return [f for f in rows if not types or f["type"] in types]

    def good(self, *types) -> list:
        return [f for f in self.features(*types) if (f.get("state") or {}).get("status") in ("ok", "warning")]

    def building(self, *kinds) -> list:
        return [e for e in self.get("/building")["elements"] if not kinds or e["kind"] in kinds]

    def files(self, *ext) -> list:
        """The files written since this step began, with one of the endings."""
        from app.core import config

        since = float(self.mark.get("at") or 0.0) - 0.005
        found = {m.group(1) for text in self.said for m in FILE.finditer(str(text))}
        folder = config.outputs_dir()
        found.update(str(p) for p in folder.rglob("*") if p.is_file())
        own = str(config.data_dir()) + os.sep
        kept = (str(folder) + os.sep, str(config.projects_dir()) + os.sep)
        found.update(p for p in written.since(since) if not p.startswith(own) or p.startswith(kept))
        out = [str(t)[5:] for t in self.said if str(t).startswith("done:") and str(t).lower().endswith(tuple(ext))]
        for p in sorted(found):
            try:
                if p.lower().endswith(tuple(ext)) and os.path.getmtime(p) >= since and os.path.getsize(p) > 0:
                    out.append(p)
            except OSError:
                continue
        return out

    def target(self, name: str) -> str:
        """A file name in the outputs folder that is not in use yet."""
        from app.core import config

        stem, ext = os.path.splitext(name)
        folder = config.outputs_dir()
        n = 1
        while (folder / name).exists():
            n += 1
            name = "%s %d%s" % (stem, n, ext)
        return str(folder / name)


def now_mark(step: Step, desk: Desk) -> dict:
    mark = {"at": time.time()}
    if step.mark is not None:
        mark["was"] = step.mark(desk)
    return mark


def box(e) -> tuple:
    b = e.bounds()
    return float(b[0]), float(b[1]), float(b[2]), float(b[3])


def size(e) -> tuple:
    b = box(e)
    return b[2] - b[0], b[3] - b[1]


def near(a: float, b: float, tol: float = 1e-6) -> bool:
    return abs(float(a) - float(b)) <= max(tol, 1e-6 * abs(b))
