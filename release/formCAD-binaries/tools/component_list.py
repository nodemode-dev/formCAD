import re

import fcbin

SPDX = set("""0BSD Apache-2.0 BSD-2-Clause BSD-3-Clause BSL-1.0 BlueOak-1.0.0 CC-BY-4.0 CC0-1.0 CDDL-1.0 FTL GPL-2.0-only GPL-2.0-or-later
GPL-3.0-only GPL-3.0-or-later HPND-sell-variant IJG ISC JasPer-2.0 LGPL-2.1-only LGPL-2.1-or-later LGPL-3.0-only LGPL-3.0-or-later Libpng MIT MIT-0
MIT-CMU MIT-open-group MPL-2.0 NCSA OFL-1.1 PSF-2.0 Python-2.0 SGI-B-2.0 TCL Unicode-3.0 Unlicense X11 X11-distribute-modifications-variant Zlib
blessing bzip2-1.0.6 libpng-2.0 libtiff""".split())
EXCEPTIONS = {"GCC-exception-3.1", "LLVM-exception", "OCCT-exception-1.0"}


def licence_entry(text):
    text = (text or "").strip()
    if not text:
        return None
    if text in SPDX:
        return [{"license": {"id": text}}]
    words = text.replace("(", " ").replace(")", " ").split()
    if len(words) > 2 and all(w in ("AND", "OR", "WITH") or w in SPDX or w in EXCEPTIONS or w.startswith("LicenseRef-") for w in words):
        return [{"expression": text}]
    return [{"license": {"name": text}}]


def hashed(digest):
    return [{"alg": "SHA-256", "content": digest}]


def works(record, table):
    """One component per work with files in the archives of a record, each file with its hash, and the files no row of the table names.
    The rows under "earlier" are works that published archives hold and new ones must not."""
    rows = table["parts"] + table.get("earlier", [])
    found, unknown = {}, []
    whole = any("*" in p["files"] for p in table["parts"])
    for triple, target in sorted(record["targets"].items()):
        for entry in target["files"]:
            rel = entry["path"]
            if rel in record["documents"] or rel == "README.md" or not (whole or fcbin.is_library(rel)):
                continue
            part = fcbin.part_of(rel, rows)
            if part is None:
                unknown.append(f"{triple}: {rel}")
            else:
                found.setdefault(part["name"], (part, {}))[1].setdefault((rel, entry["sha256"]), []).append(triple)
    return [_work(record, *found[p["name"]]) for p in rows if p["name"] in found], unknown


def _work(record, part, files):
    ref = f"{record['program']}/{re.sub('[^a-z0-9]+', '-', part['name'].lower()).strip('-')}"
    urls = [word.rstrip(";,") for word in part["source"].split() if word.startswith("https://")]
    return {
        "type": "library",
        "bom-ref": ref,
        "name": part["name"],
        "version": part["version"],
        "scope": "required",
        "licenses": licence_entry(part["licence"]),
        **({"externalReferences": [{"type": "source-distribution", "url": url} for url in dict.fromkeys(urls)]} if urls else {}),
        "properties": [
            {"name": "formcad:platforms", "value": ", ".join(sorted({t for where in files.values() for t in where}))},
            {"name": "formcad:source", "value": part["source"]},
        ],
        "components": [
            {
                "type": "file",
                "bom-ref": f"{ref}/{rel}#{digest[:16]}",
                "name": rel,
                "hashes": hashed(digest),
                "properties": [{"name": "formcad:platforms", "value": ", ".join(where)}],
            }
            for (rel, digest), where in sorted(files.items())
        ],
    }


def program(record, licence):
    ref = f"{record['program']}/program"
    return {
        "type": "application",
        "bom-ref": ref,
        "name": f"{record['program']} program",
        "version": record["release"],
        "scope": "required",
        "licenses": licence_entry(licence),
        "components": [
            {"type": "file", "bom-ref": f"{ref}/{triple}", "name": f"{triple}/{target['files'][0]['path']}", "hashes": hashed(target["files"][0]["sha256"])}
            for triple, target in sorted(record["targets"].items())
        ],
    }


def complete(bom, record, table, licence):
    """Takes the compiled works of every platform from the record. A build job knows one platform, the finished record knows all."""
    parts, unknown = works(record, table)
    own = record["program"] + "/"
    bom["components"] = [c for c in bom["components"] if not c["bom-ref"].startswith(own)] + [program(record, licence)] + parts
    root = bom["metadata"]["component"]
    root["version"] = record["release"]
    root["properties"] = [p for p in root["properties"] if p["name"] != "formcad:platforms"] + [{"name": "formcad:platforms", "value": ", ".join(sorted(record["targets"]))}]
    for row in bom["dependencies"]:
        if row["ref"] == root["bom-ref"]:
            row["dependsOn"] = [c["bom-ref"] for c in bom["components"]]
    return unknown


def gaps(bom):
    """What a parts list must not leave open: a licence and a version for every part, a hash for every package and file."""
    problems = []
    if not bom["metadata"]["component"].get("licenses"):
        problems.append("the whole has no licence")
    if not bom["components"]:
        problems.append("the list is empty")
    for comp in bom["components"]:
        if not comp.get("licenses"):
            problems.append(f"{comp['name']} {comp.get('version', '')} states no licence")
        if not comp.get("version"):
            problems.append(f"{comp['name']} has no version")
        if comp.get("purl", "").startswith(("pkg:pypi/", "pkg:npm/", "pkg:cargo/")) and not comp.get("hashes"):
            problems.append(f"{comp['name']} {comp['version']} has no hash")
        if "components" in comp and not (comp["components"] and all(f.get("hashes") for f in comp["components"])):
            problems.append(f"{comp['name']} has a file without a hash")
    return problems
