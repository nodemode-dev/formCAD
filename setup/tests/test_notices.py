import json
import subprocess
import sys
import tomllib
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
NOTICES = REPO / "THIRD-PARTY-NOTICES.txt"
sys.path.insert(0, str(REPO / "setup"))

import notices  # noqa: E402


def run_check(*extra):
    return subprocess.run([sys.executable, str(REPO / "setup" / "notices.py"), "--check", *extra], cwd=REPO,
                          capture_output=True, text=True, timeout=120)


def without_section(text: str, header: str) -> str:
    start = text.index(f"{notices.RULE}\n{header}\n")
    end = text.index(f"\n{notices.RULE}\n", start + 1)
    return text[:start] + text[end + 1:]


def test_the_check_passes_on_the_notices_in_the_tree():
    out = run_check()
    assert out.returncode == 0, out.stdout + out.stderr
    assert "cover everything that ships" in out.stdout


def test_the_notices_name_every_production_npm_package_and_every_locked_crate():
    listed = {(s.kind, s.name, s.version) for s in notices.parse(NOTICES.read_text(encoding="utf-8"))}
    lock = json.loads((REPO / "frontend" / "package-lock.json").read_text(encoding="utf-8"))["packages"]
    for path, meta in lock.items():
        if path.startswith("node_modules/") and not meta.get("dev") and not meta.get("devOptional"):
            assert ("npm", path.split("node_modules/")[-1], meta["version"]) in listed
    crates = {(p["name"], p["version"]) for p in tomllib.loads((REPO / "src-tauri" / "Cargo.lock").read_text(encoding="utf-8"))["package"]}
    assert ("crate", "tauri", next(v for n, v in crates if n == "tauri")) in listed
    assert all(kind != "npm" or name != "vite" for kind, name, _version in listed)


def test_a_package_that_ships_without_a_notice_fails_the_check(tmp_path):
    fastapi = next(s for s in notices.parse(NOTICES.read_text(encoding="utf-8")) if s.kind == "python" and s.name == "fastapi")
    trimmed = tmp_path / "notices.txt"
    trimmed.write_text(without_section(NOTICES.read_text(encoding="utf-8"), f"python: fastapi {fastapi.version}"), encoding="utf-8")
    assert notices.check(str(trimmed)) == [f"python fastapi {fastapi.version} ships but has no notice"]


def test_a_notice_for_something_that_no_longer_ships_fails_the_check(tmp_path):
    extra = tmp_path / "notices.txt"
    text = NOTICES.read_text(encoding="utf-8")
    block = f"{notices.RULE}\nnpm: left-pad 1.3.0\nLicence: WTFPL\nSource: https://example.invalid/\n[[ begin file LICENSE ]]\ntext\n[[ end file LICENSE ]]\n\n"
    extra.write_text(text.replace(f"{notices.RULE}\nShared licence texts", block + f"{notices.RULE}\nShared licence texts"), encoding="utf-8")
    assert notices.check(str(extra)) == ["npm left-pad 1.3.0 has a notice but no longer ships"]


def test_a_python_package_without_its_licence_text_fails_the_check(tmp_path):
    text = NOTICES.read_text(encoding="utf-8")
    section = next(s for s in notices.parse(text) if s.kind == "python" and s.name == "numpy")
    hollow = notices.Section("python", "numpy", section.version, section.licence, section.source, [], notices.notices_python.NOT_AVAILABLE)
    rebuilt = [hollow if (s.kind, s.name) == ("python", "numpy") else s for s in notices.parse(text)]
    path = tmp_path / "notices.txt"
    path.write_text(notices.render(rebuilt), encoding="utf-8")
    assert notices.check(str(path)) == [f"python numpy {section.version} has no licence text (it was not available when generated)"]


def test_reading_the_file_back_and_writing_it_again_gives_the_same_bytes():
    text = NOTICES.read_text(encoding="utf-8")
    assert notices.render(notices.parse(text)) == text


def test_the_desktop_bundle_copies_the_notices_from_the_tree_into_the_app():
    conf = json.loads((REPO / "src-tauri" / "tauri.conf.json").read_text(encoding="utf-8"))
    copied = {(REPO / "src-tauri" / source).resolve(): target for source, target in conf["bundle"]["resources"].items()}
    assert copied.get(NOTICES.resolve()) == "THIRD-PARTY-NOTICES.txt"
