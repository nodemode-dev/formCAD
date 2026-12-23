import logging
import re

SECRET = re.compile(r"((?:token|key)=)[^&\s\"']+", re.IGNORECASE)
LOGGERS = ("uvicorn", "uvicorn.access", "uvicorn.error")


def bare(text: str) -> str:
    return SECRET.sub(r"\1...", text)


class NoSecrets(logging.Filter):
    """A browser can hand a socket its token and key only in the address, and the server logs addresses."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.args, tuple):
            record.args = tuple(bare(a) if isinstance(a, str) else a for a in record.args)
        if isinstance(record.msg, str):
            record.msg = bare(record.msg)
        return True


def install() -> None:
    for name in LOGGERS:
        logger = logging.getLogger(name)
        if not any(isinstance(f, NoSecrets) for f in logger.filters):
            logger.addFilter(NoSecrets())
