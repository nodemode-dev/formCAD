import functools
import logging


class InterchangeError(Exception):
    def __init__(self, message: str, code: str = "invalid"):
        super().__init__(message)
        self.message = message
        self.code = code


def in_plain_words(fn):
    """A reader that trips over a damaged file refuses it in plain words. What tripped it goes to the log."""

    @functools.wraps(fn)
    def run(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except InterchangeError:
            raise
        except MemoryError as err:
            raise InterchangeError("The file needs more memory than this computer can give. It is very large or damaged.", "toobig") from err
        except Exception as err:
            if type(err).__module__.startswith("app."):
                raise InterchangeError(str(err) or "The file could not be read.") from err
            logging.getLogger("formcad.interchange").exception("a file could not be read")
            raise InterchangeError("The file could not be read. It is damaged, or it holds something FormCAD does not know.", "damaged") from err

    return run


class Report:
    def __init__(self):
        self.notes: list = []
        self.counts: dict = {}
        self.dropped: dict = {}
        self.converted: dict = {}
        self.warnings: list = []
        self.extra: dict = {}

    def count(self, what: str, n: int = 1) -> None:
        self.counts[what] = self.counts.get(what, 0) + n

    def drop(self, what: str, n: int = 1) -> None:
        self.dropped[what] = self.dropped.get(what, 0) + n

    def convert(self, what: str, n: int = 1) -> None:
        self.converted[what] = self.converted.get(what, 0) + n

    def note(self, text: str) -> None:
        if text not in self.notes and len(self.notes) < 200:
            self.notes.append(text)

    def warn(self, text: str) -> None:
        if text not in self.warnings and len(self.warnings) < 200:
            self.warnings.append(text)

    def lost(self, text: str) -> None:
        if text:
            self.warn(text)

    def to_dict(self) -> dict:
        out = {"notes": list(self.notes), "warnings": list(self.warnings), "counts": dict(self.counts), "dropped": dict(self.dropped), "converted": dict(self.converted)}
        if self.extra:
            out["extra"] = dict(self.extra)
        return out

    def summary(self) -> str:
        parts = []
        if self.dropped:
            parts.append("not saved: " + ", ".join("%d %s" % (n, k) for k, n in sorted(self.dropped.items())))
        if self.converted:
            parts.append("converted: " + ", ".join("%d %s" % (n, k) for k, n in sorted(self.converted.items())))
        parts.extend(self.warnings[:5])
        return "; ".join(parts)
