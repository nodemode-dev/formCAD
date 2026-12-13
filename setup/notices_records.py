import json
import os
from typing import List, Tuple

LGPL_URL = "https://www.gnu.org/licenses/old-licenses/lgpl-2.1.txt"
GPL_URL = "https://www.gnu.org/licenses/gpl-3.0.txt"
RECORDS = ("kernel-licence.json", "mesher-licence.json", "dwg-licence.json", "bim-licence.json")
TEXT_SUFFIXES = (".txt",)
HDRI_FOLDER = os.path.join("backend", "app", "data", "render", "env")
HDRI_SOURCE = "https://polyhaven.com/license"


def records(repo: str) -> List[dict]:
    found = []
    for name in RECORDS:
        path = os.path.join(repo, "backend", "app", "data", name)
        if os.path.isfile(path):
            with open(path, encoding="utf-8") as handle:
                found.append(json.load(handle))
    return found


def release_page(record: dict) -> str:
    url = str(record.get("url", ""))
    head, _, tail = url.partition("/releases/download/")
    tag = tail.split("/", 1)[0].format(release=record.get("release", ""))
    return f"{head}/releases/tag/{tag}" if head and tag else str(record.get("source", ""))


def _texts(record: dict) -> List[str]:
    names = []
    for entry in record.get("files", []):
        path = entry.get("path", "") if isinstance(entry, dict) else str(entry)
        if "/" not in path and path.endswith(TEXT_SUFFIXES) and path not in names:
            names.append(path)
    return sorted(names)


def _note(record: dict) -> str:
    program, page = record.get("program", ""), release_page(record)
    texts = _texts(record)
    licence = str(record.get("licence", ""))
    if not record.get("files"):
        return (f"Not bundled and not published yet. When published, {program} is an optional separate program downloaded "
                f"from {page}; its archive carries the licence text, a written offer for the source and the notices of "
                f"what it contains. Source: {record.get('source', '')}. The licence text is also at "
                f"{GPL_URL if 'GPL-3' in licence else LGPL_URL}.")
    carried = ", ".join(texts)
    full = GPL_URL if licence.startswith("GPL-3") else LGPL_URL
    return (f"Not bundled. {program} is a separate program the app downloads on request from {page}, checked file by file "
            f"against the record shipped with the app, and run as its own process. Its archive carries {carried}: the "
            f"full licence texts, the written offer for the source and the notices of everything it contains. The licence "
            f"text is also at {full}.")


def binary_sections(repo: str) -> List[Tuple[str, str, str, str, str]]:
    return [(str(r["program"]), str(r["release"]), str(r["licence"]), release_page(r), _note(r)) for r in records(repo)]


def binary_keys(repo: str) -> set:
    return {(str(r["program"]), str(r["release"])) for r in records(repo)}


def hdri_files(repo: str) -> List[str]:
    folder = os.path.join(repo, HDRI_FOLDER)
    if not os.path.isdir(folder):
        return []
    return sorted(name for name in os.listdir(folder) if name.lower().endswith((".hdr", ".exr")))


def asset_sections(repo: str) -> List[Tuple[str, str, str, str, str]]:
    names = hdri_files(repo)
    if not names:
        return []
    note = (f"Bundled: {', '.join(names)} in {HDRI_FOLDER.replace(os.sep, '/')}. Poly Haven publishes every HDRI under "
            "CC0-1.0 (public domain dedication, no attribution required); larger sizes are downloaded on request from "
            "dl.polyhaven.org with the catalogue size and SHA-256 checked. NOTICE.md names the authors.")
    return [("polyhaven-hdris", str(len(names)), "CC0-1.0", HDRI_SOURCE, note)]


def asset_keys(repo: str) -> set:
    return {(name, version) for name, version, *_rest in asset_sections(repo)}
