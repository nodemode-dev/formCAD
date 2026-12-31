#!/usr/bin/env python3
import argparse
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SOURCE = os.path.join(ROOT, "skills")
MIRRORS = {".claude/skills": os.path.join(ROOT, ".claude", "skills"), ".agents/skills": os.path.join(ROOT, ".agents", "skills")}
SKIP_DIRS = {"__pycache__", "node_modules", ".git"}
SKIP_FILES = {".DS_Store"}
RESERVED = ("anthropic", "claude")
TAG = re.compile(r"</?[A-Za-z][^>]*>")
LAUNCHER = "formCAD"
SERVER = "formcad"
USE_SKILLS = ("formcad-driving",)
APP = "formcad"
MANIFEST = os.path.join(ROOT, "agents", "manifest.json")
MANIFEST_REL = "agents/manifest.json"
APP_CARD_REL = "apps/form-app.json"
BACKEND = os.path.join(ROOT, "backend")
MCP_ROUTER = os.path.join(BACKEND, "app", "routers", "mcp.py")
MCP_STDIO = os.path.join(ROOT, "setup", "mcp")
VERSION_FILE = os.path.join(ROOT, "frontend", "src", "version.ts")
README = os.path.join(ROOT, "README.md")
README_COUNT = re.compile(r"offers (\d+) tools by default and (\d+) with `--tools all`")
DOCK = {"present": True, "name": "agent dock", "positions": ["bottom", "right"], "tabs": ["terminal", "claude-code", "codex", "cursor", "antigravity", "grok-build", "opencode", "ollama"]}
DOCK_DIR = os.path.join(ROOT, "frontend", "src", "dock")
DOCK_DIR_REL = "frontend/src/dock"
DOCK_MANIFEST = os.path.join(DOCK_DIR, "MANIFEST.json")
EXTENSIONS = None
LAUNCH = os.path.join(ROOT, LAUNCHER + (".bat" if os.name == "nt" else ""))
ARGS = ["run", "mcp"]
OLD_ARGS = ["mcp"]
LOOKUP_REL = "backend/app/services/agent_lookup.py"
LOOKUP = os.path.join(BACKEND, "app", "services", "agent_lookup.py")
LOOKUP_HASHES = {"1.0.1": "62667f9b68b7d101e1896ce617240424e33b7e498c560bc79d45f0ab26c77d51",
                 "1.0.2": "a9f23a5ece7c6a3d344eeac44246e6aa06d311be6420275375938eb4ae8a6b2a",
                 "1.1.0": "313fcd40541199c920314516026a0b225aeb4915e9a5dc26bf51d1ba05f1da8e",
                 "1.2.0": "83cce4f6826747d70ade7f0340e69602187ca27b8e386e0f913ac06b5bfd911b"}
OVERRIDE = {"claude": ("FORMCAD_CLAUDE_BIN",)}
CLIENTS = ["claude", "codex", "cursor", "antigravity", "grok"]


def files_under(base):
    found = {}
    if not os.path.isdir(base):
        return found
    for folder, dirs, names in os.walk(base):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
        for name in sorted(names):
            if name in SKIP_FILES or name.endswith(".pyc"):
                continue
            full = os.path.join(folder, name)
            found[os.path.relpath(full, base).replace(os.sep, "/")] = full
    return found


def read_bytes(path):
    with open(path, "rb") as f:
        return f.read()


def is_bad_char(cp):
    return cp == 0x2014 or 0x1F000 <= cp <= 0x1FAFF or 0x2600 <= cp <= 0x27BF or cp == 0xFE0F


def frontmatter(text):
    lines = text.split("\n")
    if not lines or lines[0].strip() != "---":
        return None
    values = {}
    for line in lines[1:]:
        if line.strip() == "---":
            return values
        found = re.match(r"^([A-Za-z_-]+):\s*(.*)$", line)
        if found:
            value = found.group(2).strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
                value = value[1:-1]
            values[found.group(1)] = value
    return None


def engine_tools():
    if BACKEND not in sys.path:
        sys.path.insert(0, BACKEND)
    from app.automation.mcp import tool_list

    return [{"name": t["name"], "annotations": t.get("annotations") or {}} for t in tool_list("all")]


def default_tools():
    if BACKEND not in sys.path:
        sys.path.insert(0, BACKEND)
    from app.automation.mcp import tool_list

    return [t["name"] for t in tool_list("core")]


def app_version():
    with open(VERSION_FILE, encoding="utf-8") as f:
        found = re.search(r"VERSION = '([^']+)'", f.read())
    return found.group(1) if found else ""


def skill_list():
    found = []
    if not os.path.isdir(SOURCE):
        return found
    for skill in sorted(d for d in os.listdir(SOURCE) if os.path.isdir(os.path.join(SOURCE, d))):
        inner = os.path.join(SOURCE, skill, "sub-skills")
        subs = []
        if os.path.isdir(inner):
            subs = sorted(d for d in os.listdir(inner) if os.path.isfile(os.path.join(inner, d, "SUB-SKILL.md")))
        found.append({"name": skill, "sub_skills": subs})
    return found


def launch():
    with open(os.path.join(ROOT, "src-tauri", "tauri.conf.json"), encoding="utf-8") as f:
        resources = json.load(f)["bundle"].get("resources") or {}
    with open(os.path.join(ROOT, "src-tauri", "src", "packaged.rs"), encoding="utf-8") as f:
        name = re.search(r'const ENGINE: &str = .*\{ "([\w-]+)" \};', f.read())
    with open(os.path.join(BACKEND, "formcad_engine.py"), encoding="utf-8") as f:
        served = "if engine_start.prepare():" in f.read()
    if "engine" not in resources or name is None or not served:
        raise SystemExit("agents: the program the app ships for MCP is not where setup/agents.py looks")
    return {"binary": name.group(1), "args": ARGS}


def build_manifest():
    tools = engine_tools()
    names = [t["name"] for t in tools]
    read_only = [t["name"] for t in tools if t["annotations"].get("readOnlyHint") is True]
    with open(MCP_ROUTER, encoding="utf-8") as f:
        http = '@router.post("/mcp")' in f.read()
    transports = (["stdio"] if os.path.isfile(MCP_STDIO) else []) + (["http"] if http else [])
    return {
        "format": "form-agent-manifest",
        "version": 1,
        "app": APP,
        "mcp": {"tools": default_tools(), "all_tools": names, "read_only": read_only, "confined": [n for n in names if n not in read_only], "transports": transports, "launch": launch()},
        "skills": skill_list(),
        "dock": DOCK,
        "extensions": EXTENSIONS,
    }


def manifest_text():
    return json.dumps(build_manifest(), indent=2, ensure_ascii=False) + "\n"


def write_manifest():
    text = manifest_text()
    current = read_bytes(MANIFEST).decode("utf-8") if os.path.isfile(MANIFEST) else None
    if current == text:
        return 0
    os.makedirs(os.path.dirname(MANIFEST), exist_ok=True)
    with open(MANIFEST, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    print(f"[agents] wrote {MANIFEST_REL}")
    return 1


def check_manifest(problems):
    try:
        text = manifest_text()
    except (OSError, ValueError, ImportError) as exc:
        problems.append(f"{MANIFEST_REL} cannot be built: {exc}")
        return
    if not os.path.isfile(MANIFEST):
        problems.append(f"{MANIFEST_REL} is missing; run ./{LAUNCHER} agents sync")
    elif read_bytes(MANIFEST).decode("utf-8", errors="replace") != text:
        problems.append(f"{MANIFEST_REL} is not what the engine's tools and the skills folder say; run ./{LAUNCHER} agents sync")


def check_readme_count(problems):
    try:
        with open(README, encoding="utf-8") as f:
            said = README_COUNT.search(f.read())
        have = (len(default_tools()), len(engine_tools()))
    except (OSError, ValueError, ImportError) as exc:
        problems.append(f"README.md tool count cannot be checked: {exc}")
        return
    if said is None:
        problems.append("README.md does not state the MCP tool count (offers N tools by default and M with `--tools all`)")
    elif (int(said.group(1)), int(said.group(2))) != have:
        problems.append(f"README.md says {said.group(1)} and {said.group(2)} MCP tools; the engine offers {have[0]} and {have[1]}")


def check_dock(problems):
    try:
        with open(DOCK_MANIFEST, encoding="utf-8") as f:
            kept = json.load(f).get("files", {})
    except (OSError, ValueError, AttributeError):
        problems.append(f"{DOCK_DIR_REL}/MANIFEST.json: missing or not JSON")
        return
    now = {} if not os.path.isdir(DOCK_DIR) else {n: hashlib.sha256(read_bytes(os.path.join(DOCK_DIR, n))).hexdigest() for n in sorted(os.listdir(DOCK_DIR)) if n != "MANIFEST.json" and os.path.isfile(os.path.join(DOCK_DIR, n))}
    for name in sorted(set(kept) | set(now)):
        if kept.get(name) != now.get(name):
            problems.append(f"{DOCK_DIR_REL}/{name}: does not match MANIFEST.json (the shared dock module changes only as a whole new version, copied from FormVis)")


def lookup_problems():
    try:
        raw = read_bytes(LOOKUP)
    except OSError:
        return [f"{LOOKUP_REL}: missing (the shared finder for the agent programs)"]
    said = re.search(rb'^VERSION = "([^"\r\n]+)"\r?$', raw, re.M)
    version = said.group(1).decode("ascii", "replace") if said else "unknown"
    if LOOKUP_HASHES.get(version) != hashlib.sha256(raw).hexdigest():
        return [f"{LOOKUP_REL}: does not match the hash recorded for version {version} (the shared finder changes only as a whole new version)"]
    return []


def lookup():
    spec = importlib.util.spec_from_file_location("formcad_agent_lookup", LOOKUP)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def mirror_one(label, target, source):
    mirror = files_under(target)
    changed = 0
    for rel in sorted(mirror):
        if rel not in source:
            os.remove(mirror[rel])
            print(f"[agents] removed {label}/{rel}")
            changed += 1
    for rel in sorted(source):
        if rel in mirror and read_bytes(mirror[rel]) == read_bytes(source[rel]):
            continue
        path = os.path.join(target, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        shutil.copyfile(source[rel], path)
        shutil.copymode(source[rel], path)
        print(f"[agents] wrote {label}/{rel}")
        changed += 1
    for folder, _dirs, _names in os.walk(target, topdown=False):
        if folder != target and not os.listdir(folder):
            os.rmdir(folder)
    print(f"[agents] {label} mirrors skills ({len(source)} files, {changed} changed)")


def sync():
    if not os.path.isdir(SOURCE):
        print("[agents] skills is missing", file=sys.stderr)
        return 1
    source = files_under(SOURCE)
    for label, target in MIRRORS.items():
        if os.path.islink(target):
            print(f"[agents] {label} is a symbolic link; remove it and run this again", file=sys.stderr)
            return 1
        mirror_one(label, target, source)
    try:
        write_manifest()
    except (OSError, ValueError, ImportError) as exc:
        print(f"[agents] {MANIFEST_REL} cannot be written: {exc}", file=sys.stderr)
        return 1
    dock = []
    check_dock(dock)
    dock.extend(lookup_problems())
    for line in dock:
        print(f"[agents] {line}", file=sys.stderr)
    return 1 if dock else 0


def check_drift(problems):
    source = files_under(SOURCE)
    for label, target in MIRRORS.items():
        if os.path.islink(target):
            problems.append(f"{label} is a symbolic link; it must be a real copy, run ./{LAUNCHER} agents sync")
            continue
        mirror = files_under(target)
        for rel in sorted(set(source) | set(mirror)):
            if rel not in mirror:
                problems.append(f"{label}/{rel} is missing; run ./{LAUNCHER} agents sync")
            elif rel not in source:
                problems.append(f"{label}/{rel} is stale; run ./{LAUNCHER} agents sync")
            elif read_bytes(source[rel]) != read_bytes(mirror[rel]):
                problems.append(f"{label}/{rel} differs from skills; run ./{LAUNCHER} agents sync")


def check_skill_format(problems):
    if not os.path.isdir(SOURCE):
        problems.append("skills is missing")
        return
    skills = sorted(d for d in os.listdir(SOURCE) if os.path.isdir(os.path.join(SOURCE, d)))
    if not skills:
        problems.append("skills holds no skill folder")
    for skill in skills:
        path = os.path.join(SOURCE, skill, "SKILL.md")
        label = f"skills/{skill}/SKILL.md"
        if not os.path.isfile(path):
            problems.append(f"{label} is missing")
            continue
        text = read_bytes(path).decode("utf-8", errors="replace")
        if len(text.split("\n")) - (1 if text.endswith("\n") else 0) >= 500:
            problems.append(f"{label} has 500 lines or more")
        meta = frontmatter(text)
        if meta is None:
            problems.append(f"{label} has no frontmatter")
            continue
        name = meta.get("name", "")
        description = meta.get("description", "")
        if not name:
            problems.append(f"{label} has no name")
        else:
            if len(name) > 64:
                problems.append(f"{label} name is longer than 64 characters")
            if name != skill:
                problems.append(f"{label} name '{name}' does not match its folder '{skill}'")
            if any(word in name.lower() for word in RESERVED):
                problems.append(f"{label} name holds a reserved word")
            if TAG.search(name):
                problems.append(f"{label} name holds an XML tag")
        pack = re.search(r"^\s+pack-version:\s*[\"']?([^\"'\s]+)", text, re.M)
        if pack and pack.group(1) != app_version():
            problems.append(f"{label} pack-version {pack.group(1)} is not the app version {app_version()}")
        if not description:
            problems.append(f"{label} has no description")
        else:
            if len(description) > 1024:
                problems.append(f"{label} description is longer than 1024 characters")
            if TAG.search(description):
                problems.append(f"{label} description holds an XML tag")
    for rel, full in sorted(files_under(SOURCE).items()):
        try:
            text = read_bytes(full).decode("utf-8")
        except UnicodeDecodeError:
            continue
        for ch in text:
            if is_bad_char(ord(ch)):
                problems.append(f"skills/{rel} holds U+{ord(ch):04X}")
                break


def load_json(rel, problems):
    path = os.path.join(ROOT, rel)
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except OSError:
        problems.append(f"{rel} is missing")
    except ValueError as exc:
        problems.append(f"{rel} is not valid JSON: {exc}")
    return None


def check_server(rel, server, problems):
    if not isinstance(server, dict):
        problems.append(f"{rel} has no {SERVER} server")
        return
    command = server.get("command")
    args = server.get("args") or []
    if not isinstance(command, str) or not isinstance(args, list):
        problems.append(f"{rel} server needs a command and an args list")
        return
    if command == "sh":
        joined = " ".join(str(a) for a in args)
        if LAUNCHER not in joined or not joined.rstrip().rstrip('"').endswith("run mcp"):
            problems.append(f"{rel} must run the {LAUNCHER} launcher with run mcp")
        return
    if os.path.basename(command) != LAUNCHER or args != ARGS:
        problems.append(f"{rel} must name the {LAUNCHER} launcher with the arguments run mcp")


def check_agent_files(problems):
    import tomllib

    for rel in (".mcp.json", ".cursor/mcp.json"):
        config = load_json(rel, problems)
        if config is not None:
            check_server(rel, (config.get("mcpServers") or {}).get(SERVER), problems)
    try:
        with open(os.path.join(ROOT, ".codex", "config.toml"), "rb") as f:
            toml = tomllib.load(f)
        check_server(".codex/config.toml", (toml.get("mcp_servers") or {}).get(SERVER), problems)
    except OSError:
        problems.append(".codex/config.toml is missing")
    except tomllib.TOMLDecodeError as exc:
        problems.append(f".codex/config.toml is not valid TOML: {exc}")
    settings = load_json(".claude/settings.json", problems)
    if settings is not None:
        mark = settings.get("attribution") or {}
        if mark.get("commit") != "" or mark.get("pr") != "" or mark.get("sessionUrl") is not False:
            problems.append(".claude/settings.json must keep attribution off (commit and pr empty, sessionUrl false)")


def check_app_card(problems):
    card = load_json(APP_CARD_REL, problems)
    if card is None:
        return
    for field, want in (("format", "form-app"), ("format_version", 2), ("id", APP), ("version", app_version())):
        if card.get(field) != want:
            problems.append(f"{APP_CARD_REL} needs {field} {want!r}, not {card.get(field)!r}; without it FormPortal refuses the file of an installed FormCAD")
    server = (card.get("agents") or {}).get("mcp") or {}
    if server.get("available") is not True or not (server.get("binary") or server.get("command")):
        problems.append(f"{APP_CARD_REL} must say that there is an MCP server and name the program that starts it")


def check():
    problems = []
    check_readme_count(problems)
    check_drift(problems)
    check_skill_format(problems)
    check_agent_files(problems)
    check_app_card(problems)
    check_manifest(problems)
    check_dock(problems)
    problems.extend(lookup_problems())
    if problems:
        for line in problems:
            print(f"[agents] {line}", file=sys.stderr)
        print(f"[agents] {len(problems)} problem(s)", file=sys.stderr)
        return 1
    print("[agents] clean: both mirrors match skills, skills pass the format gate, MCP configs name the launcher, the app card is one FormPortal reads, agents/manifest.json is current, the dock module and the finder match their hashes")
    return 0


def backup(path, dry):
    if path.exists() and not dry:
        shutil.copy2(path, path.with_name(path.name + f".bak-{time.strftime('%Y%m%d-%H%M%S')}"))


def copy_skills(root, dry, said):
    for name in USE_SKILLS:
        source = Path(SOURCE) / name
        to = root / name
        if to.exists() and files_under(str(to)).keys() == files_under(str(source)).keys() and all(
                read_bytes(p) == read_bytes(str(to / rel)) for rel, p in files_under(str(source)).items()):
            said.append(f"  skill already at {to}")
            continue
        said.append(f"  skill -> {to}")
        if not dry:
            shutil.rmtree(to, ignore_errors=True)
            to.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(source, to)


def ours(entry):
    return isinstance(entry, dict) and entry.get("args") in (ARGS, OLD_ARGS) and Path(str(entry.get("command", ""))).name == Path(LAUNCH).name


def install_claude(home, dry, said):
    said.append("Claude Code:")
    finder = lookup()
    found = finder.check(finder.find("claude", override_vars=OVERRIDE["claude"], home=home))
    claude = found.path if found.state == "runs" else None
    line = subprocess.list2cmdline([LAUNCH, *ARGS])
    if claude:
        env = finder.child_env(claude, home=home)
        have = finder.run([claude, "mcp", "get", SERVER], env, 60)
        user = have.returncode == 0 and re.search(r"(?mi)^\s*Scope:\s*User", have.stdout) is not None
        if user and LAUNCH in have.stdout:
            said.append(f"  MCP server {SERVER} already set (user scope)")
        elif user:
            said.append(f"  a server named {SERVER} that FormCAD did not write is set in Claude Code; left alone")
        else:
            said.append(f"  claude mcp add --scope user {SERVER} -- {line}")
            if not dry:
                finder.run([claude, "mcp", "add", "--scope", "user", SERVER, "--", LAUNCH, *ARGS], env, 60).check_returncode()
    else:
        said.append(f"  {finder.sentence(found, finder.install('claude'))} Once it runs: claude mcp add --scope user {SERVER} -- {line}")
    copy_skills(home / ".claude" / "skills", dry, said)


def install_codex(home, dry, said):
    said.append("Codex:")
    cfg = Path(os.environ.get("CODEX_HOME", home / ".codex")) / "config.toml"
    block = f'[mcp_servers.{SERVER}]\ncommand = {json.dumps(LAUNCH, ensure_ascii=False)}\nargs = {json.dumps(ARGS, ensure_ascii=False)}\nstartup_timeout_sec = 90\ntool_timeout_sec = 1800\n'
    text = cfg.read_text(encoding="utf-8") if cfg.exists() else ""
    found = re.search(rf"(?ms)^\[mcp_servers\.{SERVER}\]\n.*?(?=^\[|\Z)", text)
    if found and found.group(0).strip() == block.strip():
        said.append(f"  MCP server {SERVER} already in {cfg}")
        return copy_skills(home / ".agents" / "skills", dry, said)
    if found:
        command = re.search(r'(?m)^command\s*=\s*"([^"]*)"', found.group(0))
        args = re.search(r'(?m)^args\s*=\s*(\[.*\])', found.group(0))
        try:
            entry = {"command": json.loads(f'"{command.group(1)}"') if command else "", "args": json.loads(args.group(1)) if args else None}
        except ValueError:
            entry = None
        if not ours(entry):
            said.append(f"  {cfg} has a server named {SERVER} that FormCAD did not write; left alone")
            return copy_skills(home / ".agents" / "skills", dry, said)
    said.append(f"  MCP server {SERVER} -> {cfg}")
    if not dry:
        backup(cfg, dry)
        cfg.parent.mkdir(parents=True, exist_ok=True)
        new = text[:found.start()] + block + "\n" + text[found.end():] if found else (text.rstrip("\n") + "\n\n" if text.strip() else "") + block
        cfg.write_text(new, encoding="utf-8")
    copy_skills(home / ".agents" / "skills", dry, said)


def install_json(label, cfg, home, dry, said, key="mcpServers", skills=True):
    said.append(f"{label}:")
    try:
        data = json.loads(cfg.read_text(encoding="utf-8") or "{}") if cfg.exists() else {}
    except ValueError:
        data = None
    if not isinstance(data, dict) or not isinstance(data.get(key, {}), dict):
        said.append(f"  {cfg} is not an MCP servers file FormCAD can read; left alone")
        return
    entry = {"command": LAUNCH, "args": ARGS}
    have = data.get(key, {}).get(SERVER)
    if have == entry:
        said.append(f"  MCP server {SERVER} already in {cfg}")
    elif have is not None and not ours(have):
        said.append(f"  {cfg} has a server named {SERVER} that FormCAD did not write; left alone")
    else:
        said.append(f"  MCP server {SERVER} -> {cfg}")
        if not dry:
            backup(cfg, dry)
            data.setdefault(key, {})[SERVER] = entry
            cfg.parent.mkdir(parents=True, exist_ok=True)
            part = cfg.with_name(cfg.name + f".part-{os.getpid()}")
            part.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
            os.replace(part, cfg)
    if skills:
        copy_skills(home / ".agents" / "skills", dry, said)


def install_cursor(home, dry, said):
    install_json("Cursor", home / ".cursor" / "mcp.json", home, dry, said)


def install_antigravity(home, dry, said):
    cfg = home / ".gemini" / "config" / "mcp_config.json"
    older = home / ".gemini" / "antigravity-cli" / "mcp_config.json"
    install_json("Antigravity", cfg, home, dry, said, skills=False)
    if older.exists() and not cfg.exists():
        said.append(f"  an older file was seen at {older} and left alone; the documented file is {cfg}")


def grok_tables(text):
    name = rf"(?:{re.escape(SERVER)}|\"{re.escape(SERVER)}\"|'{re.escape(SERVER)}')"
    ours_head = re.compile(rf"[ \t]*\[[ \t]*mcp_servers[ \t]*\.[ \t]*{name}[ \t]*(?:\.[^\]\r\n]*)?\][ \t]*(?:#[^\r\n]*)?\r?$")
    starts = [m.start() for m in re.finditer(r"(?m)^[ \t]*\[", text)] + [len(text)]
    found = []
    for a, b in zip(starts, starts[1:]):
        lines = text[a:b].splitlines(keepends=True)
        if not ours_head.match(lines[0].rstrip("\n")):
            continue
        while len(lines) > 1 and (not lines[-1].strip() or lines[-1].lstrip().startswith("#")):
            lines.pop()
        found.append((a, a + sum(len(line) for line in lines)))
    return found


def install_grok(home, dry, said):
    import tomllib

    said.append("Grok Build:")
    cfg = Path(os.environ.get("GROK_HOME") or home / ".grok") / "config.toml"
    try:
        text = cfg.read_bytes().decode("utf-8") if cfg.exists() else ""
        data = tomllib.loads(text)
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError):
        said.append(f"  {cfg} is not a TOML file FormCAD can read; left alone")
        return
    servers = data.get("mcp_servers", {})
    if not isinstance(servers, dict):
        said.append(f"  {cfg} has an mcp_servers entry FormCAD cannot read; left alone")
        return
    have = servers.get(SERVER)
    tables = grok_tables(text)
    enabled = have.get("enabled", True) if isinstance(have, dict) and isinstance(have.get("enabled", True), bool) else True
    entry = {"command": LAUNCH, "args": ARGS, "startup_timeout_sec": 90, "tool_timeout_sec": 1800, "enabled": enabled}
    if have is not None and not ours(have):
        said.append(f"  {cfg} has a server named {SERVER} that FormCAD did not write; left alone")
    elif have == entry:
        said.append(f"  MCP server {SERVER} already in {cfg}")
    elif have is not None and not tables:
        said.append(f"  {cfg} holds the {SERVER} server inside another table; left alone")
    else:
        block = (f'[mcp_servers.{SERVER}]\ncommand = {json.dumps(LAUNCH, ensure_ascii=False)}\nargs = {json.dumps(ARGS, ensure_ascii=False)}\n'
                 f'startup_timeout_sec = 90\ntool_timeout_sec = 1800\nenabled = {"true" if enabled else "false"}\n')
        nl = "\r\n" if "\r\n" in text else "\n"
        block = block.replace("\n", nl)
        if tables:
            kept = text[:tables[0][0]] + "".join(text[b:c] for (_a, b), (c, _d) in zip(tables, tables[1:]) if text[b:c].strip()) + text[tables[-1][1]:]
            rest = kept[tables[0][0]:]
            new = kept[:tables[0][0]] + block + ("" if not rest or rest.startswith(("\n", "\r\n")) else nl) + rest
        else:
            new = (text.rstrip("\r\n") + nl + nl if text.strip() else "") + block
        try:
            after = tomllib.loads(new)
        except tomllib.TOMLDecodeError:
            after = None
        if after is None or after.get("mcp_servers", {}).get(SERVER) != entry or {k: v for k, v in after.items() if k != "mcp_servers"} != {
                k: v for k, v in data.items() if k != "mcp_servers"} or {k: v for k, v in after["mcp_servers"].items() if k != SERVER} != {
                k: v for k, v in servers.items() if k != SERVER}:
            said.append(f"  {cfg} could not be changed without touching other entries; left alone")
            return
        said.append(f"  MCP server {SERVER} -> {cfg}")
        if not dry:
            backup(cfg, dry)
            cfg.parent.mkdir(parents=True, exist_ok=True)
            part = cfg.with_name(cfg.name + f".part-{os.getpid()}")
            part.write_bytes(new.encode("utf-8"))
            os.replace(part, cfg)
    copy_skills(home / ".agents" / "skills", dry, said)


def install(clients, dry):
    home = Path(os.environ.get("HOME", str(Path.home())))
    said = []
    for client in clients or CLIENTS:
        {"claude": install_claude, "codex": install_codex, "cursor": install_cursor, "antigravity": install_antigravity, "grok": install_grok}[client](home, dry, said)
    print(("Would do (dry run):\n" if dry else "") + "\n".join(said))
    if not dry:
        print("\nRestart the clients. FormCAD's engine must be running for an agent to reach it.")
    return 0


def main():
    parser = argparse.ArgumentParser(prog=f"{LAUNCHER} agents", description="the agents kit")
    sub = parser.add_subparsers(dest="action", required=True)
    sync_parser = sub.add_parser("sync", help="mirror skills into .claude/skills and .agents/skills and write agents/manifest.json")
    sync_parser.add_argument("--check", action="store_true", help="only check, as agents check does")
    sub.add_parser("check", help="check the mirrors, the skills, the MCP configs, the manifest, the dock module and the finder")
    inst = sub.add_parser("install", help="register FormCAD's MCP server with Claude Code, Codex, Cursor, Antigravity and Grok Build for this user")
    inst.add_argument("clients", nargs="*", choices=CLIENTS, help="which clients (default all five)")
    inst.add_argument("--dry-run", action="store_true", help="say what would change and change nothing")
    args = parser.parse_args()
    if args.action == "install":
        return install(args.clients, args.dry_run)
    if args.action == "sync" and not args.check:
        return sync()
    return check()


if __name__ == "__main__":
    sys.exit(main())
