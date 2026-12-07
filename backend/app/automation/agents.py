import hashlib
import hmac
import re
import secrets
import threading
import time

from app.automation import macros
from app.core import config

CHOICES = ("ask", "allowed", "blocked")
PROFILES = ("standard", "full", "restricted")
HEADLESS_CHOICES = ("allow", "refuse")
DEFAULTS = {"choice": "ask", "profile": "standard", "headless": "allow"}
KEY = "agents"
KEY_FILE = "agents.key"
PROFILE_HEADER = "x-formcad-mcp-profile"
AGENT_HEADER = "x-formcad-agent"
ASK_SECONDS = 90.0
MAX_PATH_LINES = 6
OFFERS = ["deny", "once", "always"]
PATHLIKE = re.compile(r"(^|_)(path|file|folder|dir|out|dest|target)s?($|_)", re.IGNORECASE)
RESTRICTED_OUT = frozenset({"formcad_execute", "formcad_command_line", "formcad_script", "formcad_export", "formcad_graph_run", "formcad_open_document"})

BLOCKED = "The person has blocked outside agents in FormCAD's settings. Do not retry unless they ask you to."
NO_WINDOW = "The FormCAD window is not open, so nobody can approve this change. Ask the person to open FormCAD and allow agents there, then retry."
NO_ANSWER = "Nobody answered the permission question in the FormCAD window. Ask the person to allow outside agents there, then retry."
DECLINED = "The person declined this request in the FormCAD window. Do not retry unless they ask you to."
HEADLESS_REFUSED = ("FormCAD is running without its window and the person's settings refuse changes from outside agents then "
                    "(Settings, Agents, When no window is open). Reading still works; ask the person to allow agents, then retry.")
TOO_MANY_PATHS = ("This call names %d files or folders; FormCAD asks the person only about calls with %d or fewer, so every one can be shown. "
                  "Split the work into smaller calls.")
RESTRICTED = ("The restricted tool profile does not let an agent choose files or folders: %s is not available. "
              "Ask the person to choose the Standard or Full profile in Settings, Agents, if this is needed.")

_lock = threading.RLock()
_waiting: dict[str, dict] = {}
HEADLESS = {"on": False}
WINDOW_HEADER = "x-formcad-window"
RANK = {"restricted": 0, "standard": 1, "full": 2}
WINDOW_KEYS_KEPT = 16
_window = {"digests": []}


def claim_window_key() -> str | None:
    if HEADLESS["on"]:
        return None
    key = secrets.token_urlsafe(32)
    digest = hashlib.sha256(key.encode("utf-8")).digest()
    with _lock:
        _window["digests"] = [*_window["digests"], digest][-WINDOW_KEYS_KEPT:]
    return key


def window_ok(given: str | None) -> bool:
    if not given:
        return False
    digest = hashlib.sha256(given.encode("utf-8")).digest()
    return any(hmac.compare_digest(digest, kept) for kept in _window["digests"])


class SettingError(ValueError):
    pass


def _key() -> bytes:
    path = config.data_dir() / KEY_FILE
    with _lock:
        try:
            found = path.read_bytes()
            if len(found) >= 32:
                return found
        except OSError:
            pass
        made = secrets.token_bytes(32)
        from app.doc import container

        container.atomic_write(str(path), made, 0o600)
        return made


def _seal(values: dict) -> str:
    text = "|".join("%s=%s" % (k, values[k]) for k in sorted(DEFAULTS))
    return hmac.new(_key(), text.encode("utf-8"), hashlib.sha256).hexdigest()


def state() -> dict:
    stored = macros.load_settings().get(KEY)
    if not isinstance(stored, dict):
        return dict(DEFAULTS, changedOutside=False)
    values = {k: stored.get(k) for k in DEFAULTS}
    valid = values["choice"] in CHOICES and values["profile"] in PROFILES and values["headless"] in HEADLESS_CHOICES
    seal = stored.get("seal")
    if valid and isinstance(seal, str) and hmac.compare_digest(seal, _seal(values)):
        return dict(values, changedOutside=False)
    return dict(DEFAULTS, changedOutside=True)


def update(changes: dict) -> dict:
    allowed = {"choice": CHOICES, "profile": PROFILES, "headless": HEADLESS_CHOICES}
    for name, value in changes.items():
        if name not in allowed:
            raise SettingError("%s is not an agent setting; the settings are choice, profile and headless." % name)
        if value not in allowed[name]:
            raise SettingError("%s is one of %s." % (name, ", ".join(allowed[name])))
    with _lock:
        values = {k: v for k, v in state().items() if k in DEFAULTS}
        values.update(changes)
        data = macros.load_settings()
        data[KEY] = dict(values, seal=_seal(values))
        macros.save_settings(data)
    out = state()
    _publish({"type": "consent", "event": "choice", **out})
    return out


def _publish(event: dict) -> None:
    try:
        from app.routers.events import hub

        if hub.loop is not None:
            hub.publish(event)
    except Exception:
        pass


def _window_live() -> bool:
    try:
        from app.routers.events import hub

        return hub.loop is not None and len(hub.clients) > 0
    except Exception:
        return False


def public(request: dict) -> dict:
    return {k: request[k] for k in ("id", "agent", "what", "offers", "always", "expires", "escape", "notes") if k in request}


def describe_args(args: dict) -> list:
    import json

    def plain(value) -> str:
        text = json.dumps(value, ensure_ascii=False, separators=(", ", ": "))
        return "".join(c if c.isprintable() else " " for c in text)

    given = {k: v for k, v in args.items() if k != "document"}
    if not given:
        return []
    paths = {k: v for k, v in given.items() if PATHLIKE.search(str(k))}
    rest = {k: v for k, v in given.items() if k not in paths}
    lines = ["Arguments the agent sent:"] + ["%s: %s" % (plain(str(k))[1:-1][:60], plain(v)[:1000]) for k, v in paths.items()]
    if rest:
        text = plain(rest)
        lines.append(text if len(text) <= 240 else "%s... (%d more characters not shown)" % (text[:240], len(text) - 240))
    return lines


def too_many_paths(args: dict) -> str | None:
    count = sum(1 for k in args if str(k) != "document" and PATHLIKE.search(str(k)))
    if count <= MAX_PATH_LINES:
        return None
    return TOO_MANY_PATHS % (count, MAX_PATH_LINES)


def pending() -> list:
    with _lock:
        return [public(r) for r in _waiting.values()]


def blocked() -> bool:
    return state()["choice"] == "blocked"


def permit(agent: str, what: str, wait_s: float = ASK_SECONDS, notes: list | None = None) -> str | None:
    now = state()
    if now["choice"] == "blocked":
        return BLOCKED
    if now["choice"] == "allowed":
        return None
    if HEADLESS["on"]:
        return None if now["headless"] == "allow" else HEADLESS_REFUSED
    if not _window_live():
        return NO_WINDOW
    rid = secrets.token_urlsafe(12)
    request = {"id": rid, "agent": (agent or "")[:80], "what": what[:300], "offers": list(OFFERS), "always": "all",
               "expires": int((time.time() + wait_s) * 1000), "escape": "deny", "done": threading.Event(), "answer": None}
    if notes:
        request["notes"] = list(notes)
    with _lock:
        _waiting[rid] = request
    _publish({"type": "consent", "event": "asked", "request": public(request)})
    try:
        answered = request["done"].wait(wait_s)
    finally:
        with _lock:
            gone = _waiting.pop(rid, None) is not None
        if gone:
            _publish({"type": "consent", "event": "withdrawn", "id": rid})
    if not answered:
        return NO_ANSWER
    return None if request["answer"] in ("once", "always") else DECLINED


def answer(rid: str, reply: str) -> dict | None:
    if reply not in OFFERS:
        raise SettingError("answer is one of %s." % ", ".join(OFFERS))
    with _lock:
        request = _waiting.pop(rid, None)
    if request is None:
        return None
    if reply == "always":
        update({"choice": "allowed"})
    request["answer"] = reply
    request["done"].set()
    choice = state()["choice"]
    _publish({"type": "consent", "event": "answered", "id": rid, "answer": reply, "choice": choice})
    return {"ok": True, "id": rid, "answer": reply, "choice": choice}


def choose_profile(asked: str, tab: bool) -> str:
    asked = (asked or "").strip().lower()
    if asked and asked not in PROFILES:
        raise SettingError("Unknown MCP profile %r: the profiles are standard, full and restricted." % asked)
    ceiling = "full" if tab else state()["profile"]
    if asked and RANK[asked] < RANK[ceiling]:
        return asked
    return ceiling


def _path_schema(tool: dict) -> bool:
    props = (tool.get("inputSchema") or {}).get("properties") or {}
    return any(PATHLIKE.search(str(k)) for k in props if str(k) != "document")


def offered(tool: dict, profile: str) -> bool:
    if profile == "full":
        return True
    from app.automation import forms

    name = tool["name"]
    if name.startswith("cmd_") and name[4:] not in forms.CURATED and not (tool.get("annotations") or {}).get("readOnlyHint"):
        return False
    if profile == "standard":
        return True
    return name not in RESTRICTED_OUT and not (name.startswith("cmd_") and _path_schema(tool))


def path_refusal(tool: dict, args: dict, profile: str) -> str | None:
    if profile != "restricted":
        return None
    if any(PATHLIKE.search(str(k)) and v not in (None, "") for k, v in args.items() if str(k) != "document"):
        return RESTRICTED % tool["name"]
    return None


def asked_what(tool: dict) -> str:
    name = tool["name"]
    if name.startswith("cmd_"):
        return "run the %s command" % name[4:]
    title = (tool.get("annotations") or {}).get("title") or tool.get("title") or name
    return title[:1].lower() + title[1:]


def traffic(source: str, client: str, tool: dict | None, name: str, ok: bool, ms: int, note: str = "") -> None:
    title = ((tool or {}).get("annotations") or {}).get("title") or (tool or {}).get("title") or name
    event = {"type": "agenttraffic", "source": source, "client": (client or "")[:80], "name": name, "title": title, "ok": ok, "ms": ms, "at": int(time.time() * 1000)}
    if note:
        event["note"] = note[:300]
    _publish(event)
