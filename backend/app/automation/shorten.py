"""A long answer as text that is still whole JSON: lists and texts are shortened, and what was left out is named."""

import json

ROOM = 60000
NOTE = "This text was shortened to stay readable. The lists named in shortened show fewer rows than there are. Ask again with limit and offset, a filter or one item; structuredContent holds everything."


def dump(data) -> str:
    return json.dumps(data, separators=(",", ":"), ensure_ascii=False, default=str)


def _trim(value, rows: int, chars: int, path: str, cut: list, depth: int = 0):
    if isinstance(value, str):
        if len(value) <= chars:
            return value
        cut.append({"at": path or "answer", "shown": chars, "of": len(value), "unit": "characters"})
        return value[:chars] + "..."
    if isinstance(value, dict):
        keep = list(value.items())
        if len(keep) > rows * 4 and depth:
            cut.append({"at": path or "answer", "shown": rows * 4, "of": len(keep), "unit": "entries"})
            keep = keep[: rows * 4]
        return {k: _trim(v, rows, chars, "%s.%s" % (path, k) if path else str(k), cut, depth + 1) for k, v in keep}
    if isinstance(value, (list, tuple)):
        items = list(value)
        if len(items) > rows:
            cut.append({"at": path or "answer", "shown": rows, "of": len(items), "unit": "rows"})
            items = items[:rows]
        return [_trim(v, rows, chars, "%s[%d]" % (path, i), cut, depth + 1) for i, v in enumerate(items)]
    return value


def text(data, room: int = 0) -> str:
    room = room or ROOM
    full = dump(data)
    if len(full) <= room:
        return full
    share = room / len(full)
    most = max((len(v) for v in _lists(data)), default=200)
    rows, chars = max(1, int(most * share)), max(200, int(room / 3))
    while True:
        cut: list = []
        small = _trim(data, rows, chars, "", cut)
        out = small if isinstance(small, dict) else {"value": small}
        said = dump(dict(out, shortened=[c for c in cut if "]" not in c["at"]][:20] or cut[:20], note_on_length=NOTE))
        if len(said) <= room or rows == 1 and chars == 20:
            return said if len(said) <= room else dump({"shortened": cut[:5], "note_on_length": NOTE})
        rows, chars = max(1, int(rows * 0.7)), max(20, int(chars * 0.7))


def _lists(value, depth: int = 0):
    if depth > 6:
        return
    if isinstance(value, dict):
        for v in value.values():
            yield from _lists(v, depth + 1)
    elif isinstance(value, list):
        yield value
        for v in value[:50]:
            yield from _lists(v, depth + 1)
