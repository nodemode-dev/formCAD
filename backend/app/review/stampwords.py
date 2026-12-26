"""Fields in the words of a stamp: {sheet} or {date} fill in themselves, {?Checked by} asks."""

import re

from app.review import store as S

FIELD = re.compile(r"\{(\?)?([^{}\n]{1,60})\}")
KNOWN = ("date", "time", "user", "sheet", "title", "set", "file", "page", "pages", "scale", "project")


def values(R: dict, sid: str, n: int, author: str, project: str = "") -> dict:
    st, pg = S.get_set(R, sid), S.page_of(R, sid, n)
    now = S.now()
    scale = pg.get("scale")
    return {"date": now[:10], "time": now[11:16], "user": author, "sheet": str(pg.get("number") or pg.get("label") or n), "title": str(pg.get("title") or ""), "set": st["name"], "file": S.file_name(st), "page": str(n), "pages": str(len(st["pages"])),
            "scale": "1:%g" % scale if scale else "", "project": project}


def filled(words: str, have: dict, said: dict) -> str:
    def one(m) -> str:
        key = m.group(2).strip()
        if m.group(1):
            if str(said.get(key) or "").strip() == "":
                raise S.ReviewError("The stamp asks for %s." % key)
            return str(said[key]).strip()[:200]
        if key.lower() in have:
            return have[key.lower()]
        raise S.ReviewError("A stamp knows the fields %s, and {?Name} to ask for something. %s is none of them." % (", ".join("{%s}" % k for k in KNOWN), m.group(0)))

    return FIELD.sub(one, words)
