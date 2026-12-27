import base64
import secrets
import threading
import time

from app.automation import ops
from app.automation.ops import OpError

WAIT_S = 8.0
MAX_PNG = 24 << 20
GUIDE = ("find", "show", "say", "round", "clear")
_pending: dict = {}
_lock = threading.Lock()
NO_WINDOW = "No FormCAD window is connected to this engine, so there is nothing on screen to read. formcad_render_3d and formcad_render draw the model without a window."


def _clients() -> int:
    try:
        from app.routers.events import hub
    except Exception:
        return 0
    return len(hub.clients) if hub.loop is not None else 0


def ask(request: str, args: dict, wait_s: float = WAIT_S) -> dict:
    if not _clients():
        raise OpError(NO_WINDOW)
    from app.routers.events import hub

    rid = secrets.token_urlsafe(12)
    slot = {"done": threading.Event(), "reply": None}
    with _lock:
        _pending[rid] = slot
    try:
        hub.publish({"type": "window", "request": request, "rid": rid, **args})
        if not slot["done"].wait(wait_s):
            raise OpError("The FormCAD window did not answer within %.0f s. It may be minimised, busy or an older version." % wait_s)
        reply = slot["reply"] or {}
    finally:
        with _lock:
            _pending.pop(rid, None)
    if reply.get("error"):
        raise OpError(str(reply["error"]))
    return reply


def answer(rid: str, reply: dict) -> bool:
    with _lock:
        slot = _pending.get(rid)
        if slot is None or slot["done"].is_set():
            return False
        slot["reply"] = reply
        slot["done"].set()
    return True


def _engine_view(doc_id: str) -> dict | None:
    try:
        doc = ops.document(doc_id)
    except OpError:
        return None
    return {"document": doc.id, "space": doc.current_space, "rev": doc.rev}


def state() -> dict:
    t0 = time.monotonic()
    reply = ask("state", {})
    out = dict(reply.get("state") or {})
    out["answered_ms"] = round((time.monotonic() - t0) * 1000)
    engine = _engine_view(str(out.get("document") or ""))
    if engine is not None:
        out["engine"] = engine
        if out.get("space") and engine["space"] and str(out["space"]).casefold() != str(engine["space"]).casefold():
            out["mismatch"] = "The window shows %s; the engine's copy says %s. Trust the window." % (out["space"], engine["space"])
    return out


def capture(target: str = "auto", size: int = 1600) -> tuple[bytes, dict]:
    reply = ask("capture", {"target": target, "size": int(size)}, 15.0)
    data = str(reply.get("png") or "")
    raw = base64.b64decode(data.split(",", 1)[-1]) if data else b""
    if not raw.startswith(b"\x89PNG") or len(raw) > MAX_PNG:
        raise OpError("The window sent no usable picture.")
    return raw, {k: v for k, v in reply.items() if k != "png"}


def guide(args: dict) -> dict:
    """Finds, points and explains in the person's window; see formcad_guide."""
    what = str(args.get("what") or "")
    if what not in GUIDE:
        raise OpError("what is one of %s." % ", ".join(GUIDE))
    given = {k: str(args[k])[:400] for k in ("words", "command", "part", "text") if args.get(k)}
    if what == "find" and "words" not in given:
        raise OpError("find needs words: what the person wants to do.")
    if what == "say" and "text" not in given:
        raise OpError("say needs text.")
    if what == "show" and not {"command", "words", "part"} & set(given):
        raise OpError("show needs command, words or part.")
    return dict(ask("guide", {"what": what, **given}).get("guide") or {})


def tools() -> list:
    from app.automation.mcp import _ann, _obj, _result

    def t_state(a):
        return _result(state())

    def t_capture(a):
        png, info = capture(a.get("target", "auto"), a.get("size", 1600))
        info = dict(info, mime="image/png", bytes=len(png))
        return _result(info, False, [{"type": "image", "data": base64.b64encode(png).decode("ascii"), "mimeType": "image/png"}])

    state_desc = (
        "Read what the FormCAD window shows right now, from the window itself: the active document, the tab or space on screen "
        "(model or a layout), whether the 3D view is on, its camera (position, target, up, projection), display mode and pick level, "
        "the 2D view centre and height, the workspace, the window size and whether a command is running. engine holds the engine's "
        "own copy; mismatch says when they differ. Needs a FormCAD window connected to this engine."
    )
    capture_desc = (
        "Take a PNG of what the FormCAD window draws right now: the 3D view when it is on (with its display mode, such as shaded with "
        "edges), otherwise the 2D drawing canvas, at the window's own camera and zoom. target 3d or 2d asks for one of them. "
        "Use it to check your work as a person would see it. Needs a FormCAD window; formcad_render_3d works without one."
    )
    capture_schema = _obj({"target": {"type": "string", "enum": ["auto", "3d", "2d"]}, "size": {"type": "integer", "minimum": 200, "maximum": 4000}})
    guide_desc = (
        "Help the person find their way in the FormCAD window: where something is and how to do it themselves. "
        "'find' ({words}) lists tools for plain words ('round a corner') with their name, menu, typed name and keys. "
        "'show' ({command, words or part; text}) frames that button, or its menu, and explains it in a card in the corner. "
        "'say' ({text}) writes the next step in the card, 'round' leads through the parts of the window, 'clear' takes card and frame away. "
        "Starts no command and changes no drawing or setting. Needs a window with a document open."
    )
    guide_schema = _obj({
        "what": {"type": "string", "enum": list(GUIDE), "description": "the job"}, "words": {"type": "string", "description": "what the person wants to do"},
        "command": {"type": "string", "description": "from find, or a typed name such as fillet"}, "part": {"type": "string", "description": "Menus, Tools, Drawing area, Command line, Panels or Status bar"},
        "text": {"type": "string", "maxLength": 400, "description": "one or two short sentences in the person's language"},
    }, ["what"])
    return [
        ("formcad_guide", guide_desc, guide_schema, _ann("Show the person where things are", readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False), lambda a: _result(guide(a))),
        ("formcad_window_state", state_desc, _obj({}), _ann("Read the window's state", readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False), t_state),
        ("formcad_window_capture", capture_desc, capture_schema, _ann("Capture the window", readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False), t_capture),
    ]
