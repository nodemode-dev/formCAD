import os
import stat

import pytest

from app.services import agent_lookup

NPM_SCRIPT_SHIM = """@ECHO off\r
GOTO start\r
:find_dp0\r
SET dp0=%~dp0\r
EXIT /b\r
:start\r
SETLOCAL\r
CALL :find_dp0\r
\r
IF EXIST "%dp0%\\node.exe" (\r
  SET "_prog=%dp0%\\node.exe"\r
) ELSE (\r
  SET "_prog=node"\r
  SET PATHEXT=%PATHEXT:;.JS;=;%\r
)\r
\r
endLocal & goto #_undefined_# 2>NUL || title %COMSPEC% & "%_prog%"  "%dp0%\\node_modules\\tool\\bin\\tool.js" %*\r
"""

NPM_EXE_SHIM = """@ECHO off\r
GOTO start\r
:find_dp0\r
SET dp0=%~dp0\r
EXIT /b\r
:start\r
SETLOCAL\r
CALL :find_dp0\r
"%dp0%\\node_modules\\tool\\bin\\tool.exe"   %*\r
"""

OTHER_BATCH = """@echo off\r
set TOOL_HOME=%~dp0\r
"%TOOL_HOME%\\tool.exe" %*\r
"""


def runnable_file(path, text=""):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return path


def fake_env(tmp_path, with_node=True):
    tools = tmp_path / "tools"
    tools.mkdir(exist_ok=True)
    if with_node:
        runnable_file(tools / "node.exe")
        runnable_file(tools / "node")
    return {"PATH": str(tools), "COMSPEC": r"C:\Windows\System32\cmd.exe"}


def npm_folder(tmp_path, shim_text, target):
    folder = tmp_path / "npm"
    runnable_file(folder / "node_modules" / "tool" / "bin" / target)
    return runnable_file(folder / "tool.cmd", shim_text)


def test_an_npm_script_shim_starts_its_script_with_node_and_no_command_interpreter(tmp_path):
    env = fake_env(tmp_path)
    shim = npm_folder(tmp_path, NPM_SCRIPT_SHIM, "tool.js")
    argv = agent_lookup.start_argv([str(shim), "-c", 'key="a & b"'], env, "win32")
    script = os.path.normpath(shim.parent / "node_modules" / "tool" / "bin" / "tool.js")
    assert os.path.basename(argv[0]).lower() in ("node.exe", "node")
    assert argv[1:] == [script, "-c", 'key="a & b"']


def test_an_npm_script_shim_prefers_the_node_beside_it(tmp_path):
    env = fake_env(tmp_path)
    shim = npm_folder(tmp_path, NPM_SCRIPT_SHIM, "tool.js")
    beside = runnable_file(shim.parent / "node.exe")
    assert agent_lookup.start_argv([str(shim)], env, "win32")[0] == str(beside)


def test_an_npm_program_shim_starts_the_program_it_names(tmp_path):
    env = fake_env(tmp_path)
    shim = npm_folder(tmp_path, NPM_EXE_SHIM, "tool.exe")
    argv = agent_lookup.start_argv([str(shim), "--flag", "100%"], env, "win32")
    assert argv == [os.path.normpath(shim.parent / "node_modules" / "tool" / "bin" / "tool.exe"), "--flag", "100%"]


def test_a_script_shim_without_node_falls_back_to_the_checked_command_interpreter(tmp_path):
    env = fake_env(tmp_path, with_node=False)
    shim = npm_folder(tmp_path, NPM_SCRIPT_SHIM, "tool.js")
    assert agent_lookup.start_argv([str(shim), "--version"], env, "win32") == [env["COMSPEC"], "/c", str(shim), "--version"]


def test_a_batch_file_of_another_shape_goes_through_the_command_interpreter_with_plain_words(tmp_path):
    env = fake_env(tmp_path)
    batch = runnable_file(tmp_path / "bin" / "tool.cmd", OTHER_BATCH)
    argv = agent_lookup.start_argv([str(batch), "auth", "status"], env, "win32")
    assert argv == [env["COMSPEC"], "/c", str(batch), "auth", "status"]


@pytest.mark.parametrize("word", ["a&b", "a|b", "a<b", "a>b", "a^b", "(a)", "a!b", "%PATH%", 'say "hi"', "line\nbreak", "tab\there", "bell\x07", "del\x7f",
                                  "a & b", "plain(words)"])
def test_the_command_interpreter_is_refused_any_word_it_would_read_as_its_own(tmp_path, word):
    env = fake_env(tmp_path)
    batch = runnable_file(tmp_path / "bin" / "tool.cmd", OTHER_BATCH)
    with pytest.raises(agent_lookup.CommandLineRefused, match="standard input or a file"):
        agent_lookup.start_argv([str(batch), "--", word], env, "win32")


def test_a_spaced_program_path_with_another_spaced_word_is_refused_unless_it_has_a_short_name(tmp_path):
    env = fake_env(tmp_path)
    batch = runnable_file(tmp_path / "my tools" / "tool.cmd", OTHER_BATCH)
    assert agent_lookup.start_argv([str(batch), "--version"], env, "win32")[-2:] == [str(batch), "--version"]
    short = agent_lookup.short_name(str(batch))
    for word in ("two words", ""):
        if short == str(batch):
            with pytest.raises(agent_lookup.CommandLineRefused):
                agent_lookup.start_argv([str(batch), word], env, "win32")
        else:
            assert agent_lookup.start_argv([str(batch), word], env, "win32")[-2:] == [short, word]
    with pytest.raises(agent_lookup.CommandLineRefused):
        agent_lookup.start_argv([r"C:\Users\a@b c\tool.cmd", "--version"], env, "win32")


def test_a_refused_start_is_reported_as_a_failed_start(tmp_path):
    env = fake_env(tmp_path)
    batch = runnable_file(tmp_path / "bin" / "tool.cmd", OTHER_BATCH)
    assert isinstance(agent_lookup.CommandLineRefused("x"), OSError)
    with pytest.raises(OSError):
        agent_lookup.start_argv([str(batch), "a&b"], env, "win32")


PNPM_SHIM = """@SETLOCAL\r
@IF NOT DEFINED NODE_PATH (\r
  @SET "NODE_PATH=C:\\pnpm\\global\\5\\node_modules"\r
) ELSE (\r
  @SET "NODE_PATH=%NODE_PATH%;C:\\pnpm\\global\\5\\node_modules"\r
)\r
@IF EXIST "%~dp0\\node.exe" (\r
  "%~dp0\\node.exe"  "%~dp0\\global\\5\\node_modules\\tool\\cli.js" %*\r
) ELSE (\r
  @SET PATHEXT=%PATHEXT:;.JS;=;%\r
  node  "%~dp0\\global\\5\\node_modules\\tool\\cli.js" %*\r
)\r
"""

BUN_SHIM = '@"%~dp0\\bun.exe" "%~dp0\\install\\global\\node_modules\\tool\\cli.js" %*\r\n'


@pytest.mark.parametrize("name", ["tool.CMD", "tool.Cmd", "tool.cmd.", "tool.cmd ", "tool.bat"])
def test_an_npm_shim_in_any_letter_case_or_with_trailing_dots_or_spaces_skips_the_command_interpreter(tmp_path, name):
    env = fake_env(tmp_path)
    shim = npm_folder(tmp_path, NPM_SCRIPT_SHIM, "tool.js").rename(tmp_path / "npm" / name)
    argv = agent_lookup.start_argv([str(shim), "--", 'a "b" & c'], env, "win32")
    assert os.path.basename(argv[0]).lower() in ("node.exe", "node")
    assert argv[2:] == ["--", 'a "b" & c']


def test_a_pnpm_shim_that_sets_node_path_starts_node_and_its_script(tmp_path):
    env = fake_env(tmp_path)
    shim = runnable_file(tmp_path / "pnpm" / "tool.cmd", PNPM_SHIM)
    script = runnable_file(tmp_path / "pnpm" / "global" / "5" / "node_modules" / "tool" / "cli.js")
    argv = agent_lookup.start_argv([str(shim), "a & b"], env, "win32")
    assert os.path.basename(argv[0]).lower() in ("node.exe", "node")
    assert argv[1:] == [str(script), "a & b"]


def test_a_bun_shim_starts_the_bun_beside_it_and_its_script(tmp_path):
    env = fake_env(tmp_path)
    shim = runnable_file(tmp_path / "bun" / "tool.cmd", BUN_SHIM)
    script = runnable_file(tmp_path / "bun" / "install" / "global" / "node_modules" / "tool" / "cli.js")
    bun = runnable_file(tmp_path / "bun" / "bun.exe")
    assert agent_lookup.start_argv([str(shim), "100%"], env, "win32") == [str(bun), str(script), "100%"]


def test_a_shim_that_sets_a_variable_of_its_own_goes_through_the_checked_command_interpreter(tmp_path):
    env = fake_env(tmp_path)
    shim = runnable_file(tmp_path / "bin" / "agy.cmd", '@echo off\r\nset ELECTRON_RUN_AS_NODE=1\r\n"%~dp0\\App.exe" %*\r\n')
    runnable_file(tmp_path / "bin" / "App.exe")
    assert agent_lookup.shim_target(str(shim), env) is None
    with pytest.raises(agent_lookup.CommandLineRefused):
        agent_lookup.start_argv([str(shim), "a&b"], env, "win32")


@pytest.mark.parametrize("char", list('&|<>^()!%"') + ["\x01"])
def test_the_program_path_itself_is_held_to_the_command_interpreter_rule(tmp_path, char):
    env = fake_env(tmp_path)
    with pytest.raises(agent_lookup.CommandLineRefused, match="path of this program"):
        agent_lookup.start_argv([f"C:\\to{char}ol\\tool.cmd", "--version"], env, "win32")


def test_the_recorded_hash_matches_the_shared_finder():
    import hashlib
    import importlib.util
    from pathlib import Path

    root = Path(__file__).resolve().parents[3]
    spec = importlib.util.spec_from_file_location("formcad_setup_agents", root / "setup" / "agents.py")
    setup_agents = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(setup_agents)
    raw = (root / "backend" / "app" / "services" / "agent_lookup.py").read_bytes()
    assert setup_agents.LOOKUP_HASHES[agent_lookup.VERSION] == hashlib.sha256(raw).hexdigest()
    assert setup_agents.lookup_problems() == []


def test_an_exe_on_windows_is_started_as_given(tmp_path):
    env = fake_env(tmp_path)
    assert agent_lookup.start_argv([r"C:\Tools\claude.exe", "--", 'a "quoted" & piped | prompt'], env, "win32") == [
        r"C:\Tools\claude.exe", "--", 'a "quoted" & piped | prompt']
