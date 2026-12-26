import hashlib
import hmac
import json
import os
import re
import secrets
import threading
import time
from dataclasses import dataclass

from app.automation import macros
from app.core import config

CHOICES = ("ask", "allowed", "blocked")
PROFILES = ("standard", "full", "restricted", "readonly")
HEADLESS_CHOICES = ("allow", "refuse")
DEFAULTS = {"choice": "ask", "profile": "standard", "headless": "allow"}
KEY = "agents"
KEY_FILE = "agents.key"
SEAL_NAME = "agents-seal"
PROFILE_HEADER = "x-formcad-mcp-profile"
AGENT_HEADER = "x-formcad-agent"
ASK_SECONDS = 90.0
MAX_PATH_LINES = 6
OFFERS = ["deny", "once", "session", "always"]
GRANTS_KEY = "agentGrants"
FOLDERS_KEY = "agentFolders"
KEY_HEADER = "x-formcad-agent-key"
LINK_HEADER = "x-formcad-agent-connection"
SESSION_HEADER = "mcp-session-id"
MIN_SECRET = 16
MAX_GRANTS = 200
MAX_SESSIONS = 500
LEVELS = ("draw", "files")
PATHLIKE = re.compile(r"(^|_)(path|file|folder|dir|out|dest|target)s?($|_)", re.IGNORECASE)
FILE_KEY = re.compile(r"(^|_)(paths?|files?|filename|folders?)$")
MAYBE_PATHS = frozenset({"template", "value", "photo", "photos", "image", "weather", "dir", "out", "csv", "bcf_out"})
NAMED_PATHS = {"insert": ("name",), "-insert": ("name",), "compare": ("other",), "hatch.patterns": ("text",),"standards": ("standard",), "standardsbatch": ("standard",),
               "new": ("template",), "newfromtemplate": ("template",), "qnewtemplate": ("template",)}
RESTRICTED_OUT = frozenset({"formcad_execute", "formcad_steps","formcad_command_line", "formcad_script", "formcad_export", "formcad_graph_run", "formcad_open_document"})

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
_sessions: dict[str, str] = {}
_for_now: list[dict] = []
HEADLESS = {"on": False}
RANK = {"readonly": 0, "restricted": 1, "standard": 2, "full": 3}
READING = ("This agent may only read: the read-only profile is on (Settings, Agents, or --read-only when the server was started). %s changes something, so nothing was done.")
LOOKING = frozenset({"formcad_open_document", "formcad_execute", "formcad_steps"})
LOOKS = {
    "review_edit": ("list", "marks", "find_sheet", "punch_list", "text", "search", "signatures", "layers", "form", "compare_sets"), "takeoff_edit": ("list", "recipes", "prices", "quotes", "summary", "compare"),
    "sheets_edit": ("list",), "building_phases": ("phases", "worksets", "room_types", "names"), "steel_edit": ("profiles", "checks", "set"),
}
MOVES_THE_VIEW = frozenset({"pan", "zoom", "regen", "regenall", "redraw", "preview"})


class SettingError(ValueError):
    pass


@dataclass(frozen=True)
class Caller:
    """Who calls: the name an agent gives itself, and the hashes of the key it was set up with and of its connection."""

    name: str = ""
    key: str = ""
    link: str = ""

    @property
    def proof(self) -> str:
        return "key" if self.key else "connection" if self.link else "name" if self.name else "none"


def _digest(secret: str) -> str:
    secret = (secret or "").strip()
    return hashlib.sha256(secret.encode("utf-8")).hexdigest() if len(secret) >= MIN_SECRET else ""


def _plain_name(name) -> str:
    return "".join(c for c in name if c.isprintable()).strip()[:80] if isinstance(name, str) else ""


def open_session(name: str) -> str:
    sid = secrets.token_urlsafe(24)
    with _lock:
        _sessions[sid] = _plain_name(name)
        while len(_sessions) > MAX_SESSIONS:
            _sessions.pop(next(iter(_sessions)))
    return sid


def caller(headers, name: str = "") -> Caller:
    sid = headers.get(SESSION_HEADER) or ""
    with _lock:
        known = _sessions.get(sid)
    link = _digest(headers.get(LINK_HEADER) or "") or (_digest(sid) if known is not None else "")
    return Caller(_plain_name(headers.get(AGENT_HEADER) or "") or _plain_name(name) or known or "", _digest(headers.get(KEY_HEADER) or ""), link)


_SEAL = {"key": None}


def _key() -> bytes:
    from app.services import secrets as store

    with _lock:
        if _SEAL["key"]:
            return _SEAL["key"]
        found = store.get(SEAL_NAME)
        if found and re.fullmatch(r"[0-9a-f]{64,}", found):
            _SEAL["key"] = bytes.fromhex(found)
            return _SEAL["key"]
        path = config.data_dir() / KEY_FILE
        try:
            made = path.read_bytes()
        except OSError:
            made = b""
        if len(made) < 32:
            made = secrets.token_bytes(32)
        store.put(SEAL_NAME, made.hex())
        try:
            path.unlink()
        except OSError:
            pass
        _SEAL["key"] = made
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


def _seal_grants(value: dict) -> str:
    text = "grants|" + json.dumps({"filesAll": bool(value.get("filesAll")), "grants": value.get("grants") or []}, sort_keys=True, separators=(",", ":"))
    return hmac.new(_key(), text.encode("utf-8"), hashlib.sha256).hexdigest()


def _standing() -> dict:
    """The lasting permissions, or none at all when they were changed outside FormCAD."""
    stored = macros.load_settings().get(GRANTS_KEY)
    if stored is None:
        return {"filesAll": False, "grants": [], "changedOutside": False}
    sound = isinstance(stored, dict) and isinstance(stored.get("grants"), list) and isinstance(stored.get("seal"), str)
    if not sound or not hmac.compare_digest(stored["seal"], _seal_grants(stored)):
        return {"filesAll": False, "grants": [], "changedOutside": True}
    return {"filesAll": bool(stored.get("filesAll")), "grants": list(stored["grants"]), "changedOutside": False}


def _keep(files_all: bool, grants: list) -> None:
    value = {"filesAll": bool(files_all), "grants": grants}
    data = macros.load_settings()
    data[GRANTS_KEY] = dict(value, seal=_seal_grants(value))
    macros.save_settings(data)


def folders() -> list:
    given = macros.load_settings().get(FOLDERS_KEY, [])
    return [str(p) for p in given if isinstance(p, str) and p] if isinstance(given, list) else []


def set_folder(path: str, granted: bool) -> None:
    full = os.path.realpath(os.path.expanduser((path or "").strip()))
    if granted and (not (path or "").strip() or not os.path.isdir(full)):
        raise SettingError("%s is not a folder on this computer." % (path or "That"))
    if granted and os.path.dirname(full) == full:
        raise SettingError("A whole disk is not granted. Choose a folder in it.")
    with _lock:
        have = folders()
        keep = [p for p in have if p != path and os.path.realpath(os.path.expanduser(p)) != full]
        data = macros.load_settings()
        data[FOLDERS_KEY] = keep + [full] if granted else keep
        macros.save_settings(data)
    _tell_grants()


def granted_view() -> dict:
    with _lock:
        kept = _standing()
        rows = [dict(g, lasts="always") for g in kept["grants"]] + [dict(g, lasts="session") for g in _for_now]
    shown = [{"id": g["id"], "agent": g["agent"], "level": g["level"], "folder": g["folder"], "since": g["since"], "lasts": g["lasts"],
              "proof": Caller(g["agent"], g["key"], g["link"]).proof} for g in rows]
    return {"filesAll": kept["filesAll"], "grants": shown, "folders": folders(), "grantsChangedOutside": kept["changedOutside"]}


def _tell_grants() -> None:
    _publish({"type": "consent", "event": "grants", **granted_view()})


def set_files_all(on: bool) -> None:
    with _lock:
        _keep(on, _standing()["grants"])
    _tell_grants()


def _add_grant(who: Caller, level: str, folder: str, lasting: bool) -> None:
    grant = {"id": secrets.token_urlsafe(9), "agent": who.name, "key": who.key, "link": "" if lasting else who.link, "level": level, "folder": folder, "since": int(time.time())}

    def same(g: dict) -> bool:
        return all(g[k] == grant[k] for k in ("agent", "key", "link", "level", "folder"))

    with _lock:
        if lasting:
            kept = _standing()
            _keep(kept["filesAll"], ([g for g in kept["grants"] if not same(g)] + [grant])[-MAX_GRANTS:])
        else:
            _for_now[:] = ([g for g in _for_now if not same(g)] + [grant])[-MAX_GRANTS:]
    _tell_grants()


def revoke(gid: str | None) -> int:
    """Takes back one permission, or every one when no id is given."""
    with _lock:
        kept = _standing()
        lasting = [g for g in kept["grants"] if gid is not None and g["id"] != gid]
        now = [g for g in _for_now if gid is not None and g["id"] != gid]
        gone = len(kept["grants"]) - len(lasting) + len(_for_now) - len(now)
        if len(lasting) != len(kept["grants"]) or gid is None:
            _keep(kept["filesAll"] and gid is not None, lasting)
        _for_now[:] = now
    _tell_grants()
    return gone


def _held(who: Caller, level: str) -> list:
    if who.proof == "none":
        return []
    with _lock:
        rows = _standing()["grants"] + [g for g in _for_now if g["link"] == who.link]
    return [g for g in rows if g["level"] == level and g["agent"] == who.name and g["key"] == who.key]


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
    return {k: request[k] for k in ("id", "agent", "proof", "level", "folder", "what", "offers", "always", "expires", "escape", "notes") if k in request}


def describe_args(args: dict) -> list:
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


def permit(who: Caller, what: str, targets: list | None = None, only_files: bool = False, notes: list | None = None, wait_s: float = ASK_SECONDS) -> tuple:
    """A refusal or None, and the folders this call may write in (None: the granted folders are the only limit)."""
    from app.automation import filewrites

    targets = list(targets or [])
    now = state()
    if now["choice"] == "blocked":
        return BLOCKED, ()
    with _lock:
        everywhere = _standing()["filesAll"]
    held = [g["folder"] for g in _held(who, "files")]
    missing = [] if everywhere else [t for t in targets if not any(filewrites.inside(t, f) for f in held)]
    draws = not (only_files and targets) and now["choice"] != "allowed" and not _held(who, "draw")
    if HEADLESS["on"]:
        if (draws or missing) and now["headless"] != "allow":
            return HEADLESS_REFUSED, ()
        return None, None
    for folder in targets:
        if not filewrites.granted(folder):
            return filewrites.NOT_GRANTED % folder, ()
    if draws:
        refused = _ask(who, what, "draw", "", notes, wait_s)
        if refused:
            return refused, ()
    for folder in missing:
        refused = _ask(who, what, "files", folder, notes, wait_s)
        if refused:
            return refused, ()
    return None, None if everywhere else tuple(held + missing)


def _ask(who: Caller, what: str, level: str, folder: str, notes: list | None, wait_s: float) -> str | None:
    if not _window_live():
        return NO_WINDOW
    offers = [o for o in OFFERS if o in ("deny", "once") or (who.proof != "none" if o == "session" else bool(who.name or who.key))]
    rid = secrets.token_urlsafe(12)
    request = {"id": rid, "agent": who.name, "proof": who.proof, "level": level, "folder": folder, "what": what[:300], "offers": offers, "always": "agent",
               "expires": int((time.time() + wait_s) * 1000), "escape": "deny", "done": threading.Event(), "answer": None, "who": who}
    if notes:
        request["notes"] = list(notes)
    with _lock:
        _waiting[rid] = request
    _publish({"type": "consent", "event": "asked", "request": public(request)})
    try:
        from app.automation import calls

        answered = calls.wait(request["done"], wait_s)
    finally:
        with _lock:
            gone = _waiting.pop(rid, None) is not None
        if gone:
            _publish({"type": "consent", "event": "withdrawn", "id": rid})
    if not answered:
        return NO_ANSWER
    if blocked():
        return BLOCKED
    return None if request["answer"] in ("once", "session", "always") else DECLINED


def answer(rid: str, reply: str) -> dict | None:
    if reply not in OFFERS:
        raise SettingError("answer is one of %s." % ", ".join(OFFERS))
    with _lock:
        request = _waiting.get(rid)
        if request is not None and reply not in request["offers"]:
            raise SettingError("That answer was not offered for this request.")
        _waiting.pop(rid, None)
    if request is None:
        return None
    if reply in ("session", "always"):
        _add_grant(request["who"], request["level"], request["folder"], reply == "always")
    choice = state()["choice"]
    _settle(request, reply, choice)
    if reply in ("session", "always"):
        with _lock:
            covered = [r for r in _waiting.values() if (r["who"], r["level"], r["folder"]) == (request["who"], request["level"], request["folder"])]
            for r in covered:
                _waiting.pop(r["id"], None)
        for r in covered:
            _settle(r, reply, choice)
    return {"ok": True, "id": rid, "answer": reply, "choice": choice}


def _settle(request: dict, reply: str, choice: str) -> None:
    request["answer"] = reply
    request["done"].set()
    _publish({"type": "consent", "event": "answered", "id": request["id"], "answer": reply, "choice": choice})


def choose_profile(asked: str, tab: bool) -> str:
    asked = (asked or "").strip().lower()
    if asked and asked not in PROFILES:
        raise SettingError("Unknown MCP profile %r: the profiles are standard, full, restricted and readonly." % asked)
    ceiling = "full" if tab else state()["profile"]
    if asked and RANK[asked] < RANK[ceiling]:
        return asked
    return ceiling


def _path_schema(tool: dict) -> bool:
    props = (tool.get("inputSchema") or {}).get("properties") or {}
    if any(PATHLIKE.search(str(k)) for k in props if str(k) != "document"):
        return True
    if not tool["name"].startswith("cmd_"):
        return False
    from app.automation import forms

    return any(k in props for k in NAMED_PATHS.get(forms.command_of(tool["name"]), ()))


def _names_file(value, key: str = "", depth: int = 0) -> bool:
    if isinstance(value, dict):
        return depth < 8 and any(_names_file(v, str(k).lower(), depth + 1) for k, v in value.items())
    if isinstance(value, list):
        return depth < 8 and any(_names_file(v, key, depth + 1) for v in value)
    if not isinstance(value, str) or not value.strip():
        return False
    from app.cmd import barred

    return bool(FILE_KEY.search(key)) or (key in MAYBE_PATHS and barred.looks_like_path(value))


def offered(tool: dict, profile: str) -> bool:
    if profile == "full":
        return True
    from app.automation import forms

    name = tool["name"]
    if profile == "readonly":
        if name == "formcad_open_document":
            return state()["profile"] != "restricted"
        return name in LOOKING or name in LOOKS or bool((tool.get("annotations") or {}).get("readOnlyHint")) and name[4:] not in MOVES_THE_VIEW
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
    if _names_file({k: v for k, v in args.items() if str(k) != "document"}):
        return RESTRICTED % tool["name"]
    return None


def reading_refusal(tool: dict, args: dict) -> str | None:
    """Why the read-only profile refuses this call, or nothing. A dry run changes nothing, but it is refused as well: it runs the command."""
    from app.automation import forms
    from app.cmd import registry

    name = tool["name"]
    if name == "formcad_steps":
        return next((why for why in (reading_refusal(t, a) for t, a in forms.inner_calls(args)) if why), None)
    if name == "formcad_execute":
        spec = registry.resolve(str(args.get("command") or "").lstrip("'"))
        if spec is None or forms.only_reads(spec.name) and spec.name not in MOVES_THE_VIEW:
            return None
        return READING % spec.name.upper()
    if name == "formcad_open_document" or (tool.get("annotations") or {}).get("readOnlyHint"):
        return None
    if name in LOOKS:
        what = str(args.get("what") or "")
        return None if what in LOOKS[name] else READING % ("%s %s" % (name, what)).strip() + " It may use %s for what." % ", ".join(LOOKS[name])
    return READING % name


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
