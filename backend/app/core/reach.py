import contextlib
import contextvars
import os

from app.core import guard


def refusal(path) -> str:
    """Why an agent or a macro may not use this file or folder, or nothing. The person's own window is never refused."""
    if not guard.CALLER.get():
        return ""
    from app.cmd import barred

    return barred.open_refusal(os.path.expanduser(str(path or "")))


def need(path, error=ValueError) -> None:
    why = refusal(path)
    if why:
        raise error(why)


def linked(path, host) -> str:
    """The same for a file that a document points at. A document outside the granted folders, or not saved yet, was opened by the person, and so are its links.
    What the person has loaded in this session stays open to the document that holds it, as container.load has it."""
    if not guard.CALLER.get() or not host or refusal(host):
        return ""
    from app.doc import container

    return "" if os.path.realpath(os.path.expanduser(str(path or ""))) in container.SEEN else refusal(path)


HOST = contextvars.ContextVar("formcad_host", default="")


@contextlib.contextmanager
def host(doc):
    mark = HOST.set(getattr(doc, "path", "") or "")
    try:
        yield
    finally:
        HOST.reset(mark)
