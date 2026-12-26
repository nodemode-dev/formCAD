"""A big file is read by a second worker, so that other 3D work goes on meanwhile and a person can stop the reading. The
bodies then move into the worker that serves everything else."""

import os
import sys
import tempfile
import uuid

from app.core import busy

READS = ("xde_read", "open_step", "open_iges")
BIG = 8 << 20
EACH = 120.0


class Reading:
    """Stands for the drawing that does not exist yet in the list of running work."""

    def __init__(self, path: str) -> None:
        self.id = "read-" + uuid.uuid4().hex[:12]
        self.name = os.path.basename(path)

    def at_work(self) -> str:
        return "Reading the file"


def wanted(method: str, params: dict | None) -> bool:
    if method not in READS or sys.platform == "emscripten":
        return False
    try:
        return os.path.getsize(str((params or {}).get("path"))) >= BIG
    except OSError:
        return False


def read(kernel, command: list[str], method: str, params: dict, timeout: float) -> dict:
    reading = Reading(str(params["path"]))
    lock = busy.DocLock(reading)
    with lock:
        try:
            worker, _info = kernel.started(command, "The kernel worker", kernel.HELLO_TIMEOUT)
            try:
                with busy.lent(worker.process.kill):
                    busy.check(kernel.KernelError)
                    result = worker.call(method, params, timeout)
                    with tempfile.TemporaryDirectory(prefix="fcside_") as tmp:
                        files = []
                        for i, body in enumerate(result["bodies"]):
                            busy.check(kernel.KernelError)
                            files.append(os.path.join(tmp, "%d.brep" % i))
                            worker.call("shape_save", {"id": body["id"], "path": files[-1]}, EACH)
                        worker.stop()
                        for body, path in zip(result["bodies"], files):
                            busy.check(kernel.KernelError)
                            body["id"] = kernel.call("shape_load", {"path": path}, EACH * 2)["id"]
                            os.unlink(path)
                return result
            finally:
                worker.stop()
        except kernel.KernelError:
            busy.check(kernel.KernelError)
            raise
