import os
import time

from app.core import config, dropped


def test_a_file_saved_outside_the_projects_folder_is_listed_once_and_a_missing_one_not(engine, docs, tmp_path):
    here, gone = tmp_path / "elsewhere.fcad", tmp_path / "gone.fcad"
    for path in (gone, here):
        d = docs()
        d.command("line", points=[[0, 0], [5, 5]])
        d.save(path)
    gone.unlink()
    paths = [i["path"] for i in engine.get("/api/recent")["items"]]
    assert paths.count(str(here)) == 1 and str(gone) not in paths


def test_a_dropped_pdf_is_kept_for_the_review_that_shows_it():
    kept, old = dropped.place("a" * 12, "plan.pdf"), dropped.place("b" * 12, "part.stl")
    long_ago = time.time() - (dropped.KEEP_DAYS + 5) * 86400
    for path in (kept, old):
        open(path, "wb").close()
        os.utime(os.path.dirname(path), (long_ago, long_ago))
    dropped.place("c" * 12, "next.pdf")
    assert os.path.exists(kept) and not os.path.exists(old)
    assert kept.startswith(os.path.realpath(config.data_dir()))
