"""Texts with field codes such as %{date}. A file for other programs holds what the field says now; the code travels beside it and is
back in the drawing as long as nobody changed the text."""

import contextlib

from app.doc import blockdefs, fields
from app.doc.fields import PATTERN

KEY = "field"
HOLDS = {"text": "text", "mtext": "contents"}


def _plain(text: str) -> str:
    return str(text).replace("\r", "").replace("\n", "\\P")


class Shown:
    def __init__(self, drawing):
        self.d = drawing
        self._doc = None
        self._where: dict = {}
        self.unsettled: set = set()

    @property
    def doc(self):
        if self._doc is None:
            from app.doc.document import Document
            from app.doc.service import service

            self._doc = next((x for x in list(service.docs.values()) if x.drawing is self.d), None) or Document(self.d, "", "", "drawing", self.d.metric)
        return self._doc

    def _spaces(self, space: str) -> list:
        """The model or the layouts in which something in this space is seen."""
        if not space.startswith("block:"):
            return [space]
        if not self._where:
            for e in blockdefs.all_inserts(self.d):
                self._where.setdefault(str(e.block).casefold(), set()).add(e.owner)
        out, seen, todo = set(), set(), [space]
        while todo:
            at = todo.pop()
            if at.casefold() in seen:
                continue
            seen.add(at.casefold())
            if at.startswith("block:"):
                todo.extend(self._where.get(at[6:].casefold(), ()))
            else:
                out.add(at)
        return sorted(out) or ["model"]

    def _value(self, text: str, space: str, escape: bool) -> str:
        try:
            from app.sheetset import fields as sheets

            here = sheets.at(space if space != "model" else "")
        except ImportError:
            here = contextlib.nullcontext()

        def say(m) -> str:
            v = str(fields.value(self.doc, m.group(1), m.group(2) or ""))
            return v.replace("\\", "\\\\").replace("{", "\\{").replace("}", "\\}") if escape else v

        with here:
            return PATTERN.sub(say, text)

    def of(self, e):
        """The object as another program has to see it, or the object itself when there is no field in it."""
        name = HOLDS.get(e.kind)
        code = getattr(e, name) if name else ""
        if not name or "%{" not in code or not PATTERN.search(code):
            return e
        said = {self._value(code, s, e.kind == "mtext") for s in self._spaces(e.owner)}
        if len(said) != 1:
            self.unsettled.add(e.owner[6:])
            return e
        out = e.clone()
        text = said.pop()
        setattr(out, name, text)
        out.extra = {**out.extra, KEY: {"code": code, "said": _plain(text)}}
        return out


def back(e) -> None:
    """Puts the code back into a text that still says what its field said."""
    kept = e.extra.pop(KEY, None) if isinstance(e.extra, dict) else None
    name = HOLDS.get(e.kind)
    if isinstance(kept, dict) and name and _plain(getattr(e, name)) == kept.get("said"):
        setattr(e, name, str(kept.get("code", "")))
