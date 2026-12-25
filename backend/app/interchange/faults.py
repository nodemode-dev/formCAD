import logging
import os
import shutil
import stat
import tempfile
from contextlib import contextmanager

from app.interchange.errors import InterchangeError

FAULT = "fault"


def own(err: BaseException) -> bool:
    """An error the engine defined itself is a refusal with a text for the user; anything else is a fault."""
    return type(err).__module__.startswith("app.") and bool(str(err))


def reason(err) -> str:
    if isinstance(err, str):
        text = err
    elif isinstance(err, OSError):
        if not err.strerror:
            return str(err)
        text = err.strerror
    else:
        text = "%s: %s" % (type(err).__name__, err) if str(err) else type(err).__name__
    return " ".join(text.split())[:160].rstrip(". ") + "."


def log(what: str, err: BaseException) -> None:
    logging.getLogger("formcad.interchange").error("%s", what, exc_info=err)


def _disk(path: str) -> str:
    name = os.path.basename(path)
    if os.path.lexists(path):
        return "The file %s on disk is unchanged." % name
    return "No file %s was made." % name


def not_written(path: str, err) -> str:
    full = os.path.realpath(os.path.expanduser(path))
    ext = os.path.splitext(full)[1][1:].upper()
    if isinstance(err, OSError):
        return "The %s file was not written. %s Check that the disk has room and the folder can be written to, or choose another folder. Reason: %s" % (ext, _disk(full), reason(err))
    if ext == "FCAD":
        return "The drawing was not saved because of a fault in FormCAD. %s The drawing is still open: undo the last change and save again, or export it as DXF. Reason: %s" % (_disk(full), reason(err))
    return "The %s file was not written because of a fault in FormCAD. %s Save the drawing as .fcad to keep all of your work. Reason: %s" % (ext, _disk(full), reason(err))


def not_opened(path: str, err) -> str:
    return "The file %s was not opened because of a fault in FormCAD. The file on disk is unchanged. File, Recover may be able to read it. Reason: %s" % (os.path.basename(path), reason(err))


def not_imported(path: str, err) -> str:
    return "Nothing was imported from %s because of a fault in FormCAD. Your drawing and the file are unchanged. Open the file as a drawing of its own instead. Reason: %s" % (os.path.basename(path), reason(err))


def not_finished(err) -> str:
    return "FormCAD could not finish this because of a fault of its own. Your open drawings are still open. Reason: %s" % reason(err)


@contextmanager
def _staged(path: str, before=None):
    given = os.path.expanduser(path)
    dest = os.path.realpath(given)
    folder = os.path.dirname(dest)
    name = os.path.basename(given)
    os.makedirs(folder, exist_ok=True)
    work = tempfile.mkdtemp(prefix=".fcad-", dir=folder)
    try:
        yield os.path.join(work, name)
        if not os.path.isfile(os.path.join(work, name)):
            raise RuntimeError("the writer made no file")
        if before is not None:
            before(dest)
        for made in sorted(os.listdir(work), key=lambda n: n == name):
            to = dest if made == name else os.path.join(folder, made)
            if os.path.exists(to):
                os.chmod(os.path.join(work, made), stat.S_IMODE(os.stat(to).st_mode))
            os.replace(os.path.join(work, made), to)
    finally:
        shutil.rmtree(work, ignore_errors=True)


@contextmanager
def writing(path: str, before=None):
    """Gives a path in a temporary folder beside `path`. What is written there takes its place only when the whole
    block succeeds; `before` runs just ahead of that. Any failure leaves as an InterchangeError in plain words."""
    from app.interchange import dwg

    try:
        with _staged(path, before) as tmp:
            yield tmp
    except InterchangeError as err:
        first = err.__cause__ or err.__context__
        if err.code == "io" and isinstance(first, Exception) and not own(first):
            log("%s could not be written" % path, err)
            raise InterchangeError(not_written(path, first), "io" if isinstance(first, OSError) else FAULT) from err
        if err.code == "nodwg" and dwg._last_native_error[0]:
            log("%s could not be written" % path, err)
            raise InterchangeError(not_written(path, dwg._last_native_error[0]), FAULT) from err
        raise
    except Exception as err:
        if own(err):
            raise InterchangeError(str(err)) from err
        log("%s could not be written" % path, err)
        raise InterchangeError(not_written(path, err), "io" if isinstance(err, OSError) else FAULT) from err
