import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import audit_packages  # noqa: E402


def package(name="pillow", fixed=(), ident="GHSA-1", aliases=("CVE-1",)):
    return {"name": name, "version": "1.0", "vulns": [{"id": ident, "aliases": list(aliases), "fix_versions": list(fixed)}]}


KNOWN = [{"id": "CVE-1", "package": "pillow", "where": ["kernel"], "reason": "never called"}]


def test_only_an_explained_advisory_passes():
    judge = audit_packages.judge
    clean = {"name": "numpy", "version": "1.0", "vulns": []}
    problems, notes = judge({"kernel": [package(fixed=["1.1"]), clean]}, KNOWN)
    assert problems == [] and notes == ["kernel: pillow 1.0 has GHSA-1, fixed in 1.1; it does not reach FormCAD: never called"]
    assert judge({"kernel": [package()]}, [{**KNOWN[0], "accepted": True}]) == ([], ["kernel: pillow 1.0 has GHSA-1, not fixed yet; accepted for now: never called"])
    assert judge({"kernel": [clean]}, KNOWN) ==([], ["kernel: CVE-1 is no longer reported; remove its row"])
    assert judge({"engine": [package()]}, KNOWN)[0] == ["engine: pillow 1.0 has GHSA-1, not fixed yet"]
    assert judge({"kernel": [package(), package("scipy", ["2.0"], "GHSA-2", [])]}, KNOWN)[0] == ["kernel: scipy 1.0 has GHSA-2, fixed in 2.0"]
    assert judge({"mesher": [{"name": "odd", "version": "1", "skip_reason": "not on PyPI"}]}, KNOWN)[0] == ["mesher: odd was not checked: not on PyPI"]


def test_every_known_advisory_has_a_reason_and_a_locked_package():
    for row in json.loads(audit_packages.KNOWN.read_text(encoding="utf-8"))["advisories"]:
        assert row["reason"] and row["where"]
        for part in row["where"]:
            lock = (audit_packages.ROOT / audit_packages.LOCKS[part][0]).read_text(encoding="utf-8")
            assert "\n%s==" % row["package"] in lock or '\nname = "%s"\n' % row["package"] in lock
