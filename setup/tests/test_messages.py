import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "setup"))

import messages  # noqa: E402


def test_the_list_of_engine_messages_is_current_and_a_bad_translation_is_turned_away(tmp_path, monkeypatch):
    out = subprocess.run([sys.executable, str(REPO / "setup" / "messages.py"), "check"], cwd=REPO, capture_output=True, text=True, timeout=170)
    assert out.returncode == 0, out.stdout[-3000:]

    lists = tmp_path / "messages"
    monkeypatch.setattr(messages, "LISTS", str(lists))
    english = ["No profile {1} in the catalogue.", "Specify point", "Pick {1} of {2}", "Sheet [List/New]"]
    for group in messages.GROUPS:
        messages.write(str(lists / (group + ".ts")), messages.file_text(messages.with_keys(english if group == "common" else [], {})))
    messages.out(str(tmp_path / "work"))
    (tmp_path / "work" / "errors_common.de.txt").write_text("1|Kein Profil {1} im Katalog.\n2|Punkt \u2014 angeben\n3|{2}: {1} wählen\n4|Blatt [Liste/Neu]\n9|Nichts\n", encoding="utf-8")
    assert messages.take(str(tmp_path / "work"), str(tmp_path / "work")) == 1
    kept = messages.read_rows(str(lists / "de" / "common.ts"), [])
    assert sorted(kept.values()) == ["Kein Profil {1} im Katalog.", "{2}: {1} wählen"]
