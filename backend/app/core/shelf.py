"""The open documents, and who made each of them."""

import contextvars

from app.core import guard

TWIN: contextvars.ContextVar = contextvars.ContextVar("formcad_twin", default=None)


class Shelf(dict):
    """The documents by id. One that an agent or a macro opened or made is marked, because its links are not the person's choice.
    While a dry run is going its own thread of work finds the copy under the document's id; nobody else does."""

    def get(self, key, default=None):
        twin = TWIN.get()
        return twin if twin is not None and key == twin.id else super().get(key, default)

    def __getitem__(self, key):
        twin = TWIN.get()
        return twin if twin is not None and key == twin.id else super().__getitem__(key)

    def __setitem__(self, key, doc) -> None:
        if guard.CALLER.get() and key not in self:
            doc.made_by = guard.CALLER.get()
        super().__setitem__(key, doc)


def install() -> None:
    from app.doc.service import service

    with service.lock:
        if not isinstance(service.docs, Shelf):
            service.docs = Shelf(service.docs)
