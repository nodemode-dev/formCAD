from __future__ import annotations

import json
import os
import secrets
import subprocess
import threading
import time
from pathlib import Path

from app.core import config, guard
from app.services import agent_lookup, providers, terminal

CONTRACT = "2.3.1"
KINDS = ("claude", "codex", "cursor", "antigravity", "grok", "opencode", "ollama")
OWN_FOLDER = ("antigravity", "grok", "opencode")
OVERRIDES = {"claude": ("FORMCAD_CLAUDE_BIN",), "codex": ("FORMCAD_CODEX_BIN",), "cursor": ("FORMCAD_CURSOR_BIN",), "antigravity": ("FORMCAD_ANTIGRAVITY_BIN",),
             "grok": ("FORMCAD_GROK_BIN",), "opencode": ("FORMCAD_OPENCODE_BIN",), "ollama": ("FORMCAD_OLLAMA_BIN",)}
agent_lookup.register("grok", "Grok Build", **{k: v for k, v in agent_lookup.PROGRAMS["grok"].items() if k != "title"})
agent_lookup.register("opencode", "OpenCode", ("opencode",), setting="opencodeBin", install="curl -fsSL https://opencode.ai/install | bash",
                      install_windows="npm install -g opencode-ai", home=(".opencode/bin",), windows=("roaming:npm",))
agent_lookup.register("ollama", "Ollama", ("ollama",), setting="ollamaBin", install="curl -fsSL https://ollama.com/install.sh | sh",
                      install_windows="irm https://ollama.com/install.ps1 | iex", windows=("local:Programs/Ollama",))
OPENCODE_FILE = "opencode.json"
NOTE_FILE = "FORMCAD.md"
SHELL_WAIT = 10.0
CHECK_WAIT = 15.0
CACHE_SECONDS = 60.0
SERVER = "formcad_tab"
TOKEN_VAR = "FORMCAD_TAB_TOKEN"
MCP_URL_VAR = "FORMCAD_MCP_URL"
HEADER = "X-FormCAD-Token"
SCOPE = ("/mcp",)
NOTE = ("You are running in a tab of the agent dock inside FormCAD, the drafting and modelling app open on this computer. "
        "The formcad_tab MCP server is that window's engine: its formcad_* tools act on the drawings open there, and the person sees every change. "
        "Use the formcad-driving skill when it is available.")
BESIDE = ".formcad-tab"
PASTE = ("\x1b[200~", "\x1b[201~")
_cache: dict = {"at": 0.0, "value": None}
_open_lock = threading.Lock()
_files: dict[str, list[Path]] = {}


def mcp_url(port: int) -> str:
    return f"http://127.0.0.1:{port}/mcp"


def child_env(path: str | None = None) -> dict:
    return agent_lookup.child_env(path, shell_timeout=SHELL_WAIT)


def located(kind: str, fresh: bool = False) -> agent_lookup.Found:
    found = agent_lookup.find(kind, setting=None, override_vars=OVERRIDES.get(kind, ()), shell_timeout=SHELL_WAIT, fresh=fresh)
    return agent_lookup.check(found, child_env(found.path), CHECK_WAIT, fresh)


def usable(kind: str) -> agent_lookup.Found:
    found = located(kind)
    return found if found.state == "runs" else located(kind, fresh=True)


def said(found: agent_lookup.Found) -> str:
    return agent_lookup.sentence(found, agent_lookup.install(found.program), "")


def _signed_in(path: str) -> bool | None:
    if os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("CLAUDE_CODE_OAUTH_TOKEN"):
        return True
    try:
        out = agent_lookup.run([path, "auth", "status"], child_env(path), CHECK_WAIT)
        data = json.loads(out.stdout)
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    return bool(data.get("loggedIn")) if isinstance(data, dict) and "loggedIn" in data else None


def report(fresh: bool = False) -> dict:
    if not fresh and _cache["value"] is not None and time.time() - _cache["at"] < CACHE_SECONDS:
        return _cache["value"]
    out = {}
    for kind in KINDS:
        found = located(kind, fresh)
        install = agent_lookup.install(kind)
        signed = _signed_in(found.path) if kind == "claude" and found.state == "runs" and found.path else None
        out[kind] = agent_lookup.answer(found, install, "") | {"signedIn": signed, "install": install, "title": found.title, "label": found.title}
        if found.state != "runs":
            out[kind]["note"] = out[kind]["said"]
    ollama = out.get("ollama")
    if ollama and not ollama.get("installed"):
        server = providers.find(providers.stored()[0], "ollama")
        if server and providers.answers(server):
            ollama["note"] = ollama["said"] = f"An Ollama server answers at {server['base_url']}; choose Ollama in Preferences, Assistant to use its models."
    _cache.update(at=time.time(), value=out)
    return out


def tab_folder(kind: str) -> Path:
    folder = config.data_dir() / "agent-tabs" / kind
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def _write_private(path: Path, data: dict) -> None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    part = path.with_name(path.name + f".part-{os.getpid()}")
    with os.fdopen(os.open(part, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as fh:
        fh.write(json.dumps(data, indent=2) + "\n")
    os.replace(part, path)


def _servers(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8") or "{}") if path.exists() else {}
    if not isinstance(data, dict) or not isinstance(data.get("mcpServers", {}), dict):
        raise OSError(f"{path} is not an MCP servers file FormCAD can read, so it was left alone")
    return data


def antigravity_file(folder: Path) -> Path:
    return folder / ".agents" / "mcp_config.json"


def write_antigravity(folder: Path, port: int, token: str) -> None:
    path = antigravity_file(folder)
    data = _servers(path)
    data.setdefault("mcpServers", {})[SERVER] = {"serverUrl": mcp_url(port), "headers": {HEADER: token}}
    _write_private(path, data)


def remove_antigravity(folder: Path, token: str) -> None:
    path = antigravity_file(folder)
    try:
        data = _servers(path)
        entry = data.get("mcpServers", {}).get(SERVER)
        if not isinstance(entry, dict) or (entry.get("headers") or {}).get(HEADER) != token:
            return
        del data["mcpServers"][SERVER]
        _write_private(path, data)
    except (OSError, ValueError):
        return


def grok_file(folder: Path) -> Path:
    return folder / ".mcp.json"


def write_grok(folder: Path, port: int, token: str) -> None:
    path = grok_file(folder)
    data = _servers(path)
    data.setdefault("mcpServers", {})[SERVER] = {"type": "http", "url": mcp_url(port), "headers": {HEADER: token}}
    _write_private(path, data)


def remove_grok(folder: Path, token: str) -> None:
    path = grok_file(folder)
    try:
        data = _servers(path)
        entry = data.get("mcpServers", {}).get(SERVER)
        if not isinstance(entry, dict) or (entry.get("headers") or {}).get(HEADER) != token:
            return
        del data["mcpServers"][SERVER]
        _write_private(path, data)
    except (OSError, ValueError):
        return


def write_opencode(folder: Path, port: int, token: str) -> None:
    entry = {"type": "remote", "url": mcp_url(port), "headers": {HEADER: "{env:" + TOKEN_VAR + "}"}, "enabled": True}
    _write_private(folder / OPENCODE_FILE, {"$schema": "https://opencode.ai/config.json", "mcp": {SERVER: entry}, "instructions": [NOTE_FILE]})
    (folder / NOTE_FILE).write_text(NOTE + "\n", encoding="utf-8")


def remove_opencode(folder: Path, token: str) -> None:
    for name in (OPENCODE_FILE, NOTE_FILE):
        try:
            (folder / name).unlink()
        except OSError:
            pass


def write_own(kind: str, folder: Path, port: int, token: str) -> None:
    {"grok": write_grok, "opencode": write_opencode}.get(kind, write_antigravity)(folder, port, token)


def remove_own(kind: str, folder: Path, token: str) -> None:
    {"grok": remove_grok, "opencode": remove_opencode}.get(kind, remove_antigravity)(folder, token)


def ollama_model(path: str) -> str | None:
    chosen = (providers.find(providers.stored()[0], "ollama") or {}).get("model")
    if chosen:
        return chosen
    try:
        out = agent_lookup.run([path, "list"], child_env(path), CHECK_WAIT)
    except (OSError, subprocess.SubprocessError):
        return None
    rows = [line.split()[0] for line in (out.stdout or "").splitlines()[1:] if line.strip()]
    return rows[0] if rows else None


def write_cursor(folder: Path) -> None:
    path = folder / ".cursor" / "mcp.json"
    entry = {"url": "${env:" + MCP_URL_VAR + "}", "headers": {HEADER: "${env:" + TOKEN_VAR + "}"}}
    try:
        data = _servers(path)
    except (OSError, ValueError):
        return
    if data.get("mcpServers", {}).get(SERVER) == entry:
        return
    data.setdefault("mcpServers", {})[SERVER] = entry
    _write_private(path, data)


def _new_private(path: Path, text: str) -> Path:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as fh:
        fh.write(text)
    return path


def tab_file(token: str, stem: str, suffix: str, text: str) -> str:
    path = _new_private(config.data_dir() / "agent-tabs" / "claude" / f"{stem}-{secrets.token_hex(8)}{suffix}", text)
    _files.setdefault(token, []).append(path)
    return str(path)


def drop_files(token: str) -> None:
    for gone in _files.pop(token, []):
        try:
            gone.unlink()
            if gone.parent.name == BESIDE:
                gone.parent.rmdir()
        except OSError:
            pass


def spaced(word: str) -> bool:
    return any(c in word for c in " \t")


def beside(folder: Path, token: str, *paths: str) -> list[str]:
    home = folder / BESIDE
    home.mkdir(mode=0o700, exist_ok=True)
    out = []
    for path in paths:
        source = Path(path)
        copy = _new_private(home / f"{secrets.token_hex(8)}{source.suffix}", source.read_text(encoding="utf-8"))
        _files.setdefault(token, []).append(copy)
        out.append(os.path.join(BESIDE, copy.name))
    return out


def claude_config(port: int) -> str:
    return json.dumps({"mcpServers": {SERVER: {"type": "http", "url": mcp_url(port), "headers": {HEADER: "${" + TOKEN_VAR + "}"}}}})


def claude_args(mcp_file: str, prompt: str | None, resume: str | None, note: str | None = None) -> list[str]:
    args = ["--mcp-config", mcp_file, "--allowedTools", f"mcp__{SERVER}"] + (["--append-system-prompt-file", note] if note else ["--append-system-prompt", NOTE])
    if resume:
        args += ["--resume", resume]
    if prompt:
        args += ["--", prompt]
    return args


def claude_launch(path: str, port: int, prompt: str | None, resume: str | None, token: str, folder: Path) -> tuple[list[str], str | None]:
    mcp_file = tab_file(token, "mcp", ".json", claude_config(port))
    try:
        return agent_lookup.start_argv([path, *claude_args(mcp_file, prompt, resume)]), None
    except agent_lookup.CommandLineRefused:
        if not agent_lookup.windows():
            raise
    note = tab_file(token, "note", ".txt", NOTE)
    path, mcp_file, note = agent_lookup.short_name(path), agent_lookup.short_name(mcp_file), agent_lookup.short_name(note)
    if spaced(mcp_file) or spaced(note):
        mcp_file, note = beside(folder, token, mcp_file, note)
    try:
        return agent_lookup.start_argv([path, *claude_args(mcp_file, prompt, resume, note)]), None
    except agent_lookup.CommandLineRefused:
        if not prompt:
            raise
    return agent_lookup.start_argv([path, *claude_args(mcp_file, None, resume, note)]), prompt


def codex_args(port: int, bare: bool = False) -> list[str]:
    if bare:
        return ["-c", f"mcp_servers.{SERVER}.url={mcp_url(port)}", "-c", f"mcp_servers.{SERVER}.env_http_headers.{HEADER}={TOKEN_VAR}"]
    return ["-c", f'mcp_servers.{SERVER}.url="{mcp_url(port)}"',
            "-c", f'mcp_servers.{SERVER}.env_http_headers={{"{HEADER}"="{TOKEN_VAR}"}}']


def program_argv(kind: str, path: str, port: int, prompt: str | None, resume: str | None, token: str, folder: Path) -> tuple[list[str], str | None]:
    if kind == "claude":
        return claude_launch(path, port, prompt, resume, token, folder)
    if kind == "ollama":
        model = ollama_model(path)
        return agent_lookup.start_argv([path, "run", model] if model else [path, "list"]), None
    if kind != "codex":
        return agent_lookup.start_argv([path]), None
    try:
        return agent_lookup.start_argv([path, *codex_args(port)]), None
    except agent_lookup.CommandLineRefused:
        if not agent_lookup.windows():
            raise
    return agent_lookup.start_argv([path, *codex_args(port, bare=True)]), None


def type_when_ready(session: terminal.Session, text: str, limit: float = 45.0) -> None:
    def wait() -> None:
        started, seen, still = time.time(), "", 0.0
        while session.alive and time.time() - started < limit:
            time.sleep(0.3)
            now = session.scrollback()[-2000:]
            still = still + 0.3 if now and now == seen else 0.0
            seen = now
            if still >= 1.5:
                terminal.write(session.id, PASTE[0] + text.replace("\r\n", "\n").replace("\r", "\n") + PASTE[1] + "\r")
                return
    threading.Thread(target=wait, name=f"first-message-{session.id}", daemon=True).start()


def _forget_when_done(session: terminal.Session) -> None:
    def wait() -> None:
        while session.alive and session.id in terminal.SESSIONS:
            time.sleep(1.0)
        agent_lookup.forget()
        _cache["value"] = None
    threading.Thread(target=wait, name=f"install-{session.id}", daemon=True).start()


def install_tab(kind: str, cols: int, rows: int) -> dict:
    if kind not in KINDS:
        raise KeyError(kind)
    title = agent_lookup.PROGRAMS[kind]["title"]
    env = terminal.base_env()
    argv = agent_lookup.install_argv(kind, env)
    if not argv:
        raise ValueError(f"FormCAD has no install command for {title} on this computer.")
    with _open_lock:
        running = next((s for s in terminal.SESSIONS.values() if s.kind == "shell" and s.alive and s.title == f"Install {title}"), None)
        if running is not None:
            return running.describe()
        session = terminal.open_session(str(Path.home()), cols, rows, f"Install {title}", argv, env, "shell")
    line = agent_lookup.install(kind)
    session.lead(f"{'PS>' if agent_lookup.windows() else '$'} {line}\r\n")
    _forget_when_done(session)
    return session.describe() | {"install": line}


def open_terminal(kind: str, port: int, cols: int, rows: int, prompt: str | None = None, resume: str | None = None) -> dict:
    if kind not in KINDS:
        raise ValueError(f"No agent program called {kind}")
    with _open_lock:
        if kind == "claude" and prompt and not resume:
            running = terminal.live("claude")
            if running is not None:
                terminal.write(running.id, PASTE[0] + prompt.replace("\r\n", "\n").replace("\r", "\n") + PASTE[1] + "\r")
                return running.describe()
        found = usable(kind)
        if found.state != "runs" or not found.path:
            raise LookupError(said(found))
        own = tab_folder(kind) if kind in OWN_FOLDER else None
        folder = own or Path(terminal.workdir())
        token = guard.issue_run_token(SCOPE)
        env = agent_lookup.child_env(found.path, base=terminal.base_env(), extra={TOKEN_VAR: token, MCP_URL_VAR: mcp_url(port)}, shell_timeout=SHELL_WAIT)
        try:
            argv, later = program_argv(kind, found.path, port, prompt, resume, token, folder)
            if kind == "cursor":
                write_cursor(folder)
            if own:
                write_own(kind, own, port, token)
            session = terminal.open_session(str(folder), cols, rows, found.title, argv, env, kind)
        except BaseException:
            guard.revoke_run_token(token)
            drop_files(token)
            if own:
                remove_own(kind, own, token)
            raise
        session.on_close.append(lambda: guard.revoke_run_token(token))
        session.on_close.append(lambda: drop_files(token))
        if own:
            session.on_close.append(lambda: remove_own(kind, own, token))
        if later:
            type_when_ready(session, later)
        return session.describe()
