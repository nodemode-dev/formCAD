import json
import re

ESCAPED = re.compile(rb"\\u[dD][89a-fA-F]")


def clean(s: str) -> str:
    if s.isascii():
        return s
    try:
        s.encode("utf-8")
        return s
    except UnicodeEncodeError:
        return s.encode("utf-16-le", "surrogatepass").decode("utf-16-le", "replace")


def clean_deep(value):
    if isinstance(value, str):
        return clean(value)
    if isinstance(value, dict):
        return {clean_deep(k): clean_deep(v) for k, v in value.items()}
    if isinstance(value, list):
        return [clean_deep(v) for v in value]
    if isinstance(value, tuple):
        return tuple(clean_deep(v) for v in value)
    return value


def clean_drawing(d) -> None:
    for ent in d.ents.values():
        for name, value in list(vars(ent).items()):
            if isinstance(value, (str, dict, list, tuple)):
                setattr(ent, name, clean_deep(value))
    for table in d.tables.values():
        for rec in list(table.values()):
            name = rec.get("name")
            fixed = clean_deep(rec)
            if fixed == rec:
                continue
            if isinstance(name, str):
                table.drop(name)
            table.put(fixed)
    d.spaces = {clean(k): v for k, v in d.spaces.items()}
    d.header = clean_deep(d.header)
    d.foreign = clean_deep(d.foreign)
    d.relations = clean_deep(d.relations)


class PlainText:
    """Half of a UTF-16 pair can be written in JSON but never sent back as UTF-8, so it is replaced before a route
    sees the body."""

    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        kind = next((v for k, v in scope.get("headers", []) if k.lower() == b"content-type"), b"") if scope["type"] == "http" else b""
        if b"json" not in kind.lower():
            await self.app(scope, receive, send)
            return
        chunks = []
        while True:
            message = await receive()
            if message["type"] != "http.request":
                chunks = None
                break
            chunks.append(message.get("body", b""))
            if not message.get("more_body"):
                break
        if chunks is None:
            return
        body = b"".join(chunks)
        if ESCAPED.search(body):
            try:
                given = json.loads(body)
                fixed = clean_deep(given)
                if fixed != given:
                    body = json.dumps(fixed).encode("utf-8")
                    size = str(len(body)).encode()
                    scope = {**scope, "headers": [(k, size if k.lower() == b"content-length" else v) for k, v in scope["headers"]]}
            except (ValueError, RecursionError):
                pass
        sent = False

        async def replay():
            nonlocal sent
            if sent:
                return await receive()
            sent = True
            return {"type": "http.request", "body": body, "more_body": False}

        await self.app(scope, replay, send)
