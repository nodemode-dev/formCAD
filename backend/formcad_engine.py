import json
import os
import sys

import engine_start

PORT_NAME = "engine.port"


def resource_dir() -> str:
    return getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))


def selfcheck() -> int:
    info = {"python": sys.version.split()[0]}
    for name in ("fastapi", "uvicorn", "numpy", "scipy.optimize", "ezdxf", "keyring", "httpx", "uharfbuzz", "manifold3d", "fast_simplification", "blake3", "sqlite3", "mujoco", "pyclipper", "scipy.ndimage", "skfem"):
        try:
            module = __import__(name)
            info[name] = getattr(module, "__version__", "ok")
        except Exception as exc:
            info[name] = f"missing: {exc}"
    from app import __version__

    info["formcad"] = __version__
    info["dist_bundled"] = os.path.isdir(os.path.join(resource_dir(), "frontend_dist"))
    info["notices_bundled"] = os.path.isfile(os.path.join(resource_dir(), "THIRD-PARTY-NOTICES.txt"))
    try:
        import importlib

        import app.main
        from app.services import kernel

        for path, _prefix in app.main.ROUTERS:
            importlib.import_module(path)
        record = kernel.record()
        info["app"] = "ok"
        info["routers"] = len(app.main.ROUTERS)
        info["kernel_record"] = "ok" if record.get("program") == "formcad-kernel" else "missing"
        from app.services import mesher

        info["mesher_record"] = "ok" if mesher.record().get("program") == "formcad-mesher" else "missing"
        from app.services import bim

        info["bim_record"] = "ok" if bim.record().get("program") == "formcad-bim" else "missing"
        import app.sim.registry as sim_registry

        sim_registry.load()
        info["sim_solvers"] = len(sim_registry.SOLVERS)
    except Exception as exc:
        info["app"] = f"failed: {exc!r}"
        print(json.dumps(info))
        return 1
    print(json.dumps(info))
    notices_ok = info["notices_bundled"] or not getattr(sys, "frozen", False)
    return 0 if info["kernel_record"] == "ok" and info["mesher_record"] == "ok" and info["bim_record"] == "ok" and notices_ok else 1


def watch_parent(data=None) -> None:
    shell = os.environ.get("FORMCAD_SHELL_PID", "")
    watched = int(shell) if shell.isdigit() and int(shell) > 0 else 0
    parent = os.getppid()
    if os.name != "posix" and not watched:
        return
    if not watched and parent <= 1:
        return
    import shutil
    import threading
    import time

    from app.core import runtime

    def run() -> None:
        if watched:
            while runtime._alive(watched):
                time.sleep(2)
        else:
            while os.getppid() == parent:
                time.sleep(2)
        if data is not None:
            try:
                if json.loads((data / PORT_NAME).read_text(encoding="utf-8")).get("pid") == os.getpid():
                    (data / PORT_NAME).unlink()
            except (OSError, ValueError, AttributeError):
                pass
            runtime.release(data)
        unpacked = getattr(sys, "_MEIPASS", "")
        if os.path.basename(unpacked).startswith("_MEI"):
            shutil.rmtree(unpacked, ignore_errors=True)
        os._exit(0)

    threading.Thread(target=run, name="formcad-parent-watch", daemon=True).start()


def run_cli(argv: list[str]) -> int:
    from app.automation import cli

    return cli.main(argv)


def start_control(data, server) -> None:
    raw = os.environ.get("FORMCAD_CONTROL_PORT", "").strip()
    if not raw:
        return
    from app.automation import control

    def stop() -> None:
        server.should_exit = True

    control.m_quit.callback = stop

    try:
        listener = control.start(int(raw), data)
    except (ValueError, OSError) as err:
        print(f"control port not started: {err}", file=sys.stderr)
        return
    if listener.error:
        print(f"control port not started: {listener.error}", file=sys.stderr)
    else:
        print(f"control protocol on 127.0.0.1:{listener.port}, token file {listener.token_path}", file=sys.stderr)


def announce_port(server, data) -> None:
    import threading
    import time

    def run() -> None:
        for _ in range(600):
            if server.started and server.servers:
                break
            time.sleep(0.1)
        else:
            return
        try:
            port = server.servers[0].sockets[0].getsockname()[1]
            (data / PORT_NAME).write_text(json.dumps({"pid": os.getpid(), "port": port}), encoding="utf-8")
        except (OSError, IndexError):
            return

    threading.Thread(target=run, name="formcad-port-file", daemon=True).start()


def leading_settings_dir(argv: list[str]):
    if not argv or not (argv[0] == "--settings-dir" or argv[0].startswith("--settings-dir=")):
        return None
    if argv[0] == "--settings-dir":
        if len(argv) < 2:
            return None
        value, rest = argv[1], argv[2:]
    else:
        value, rest = argv[0].partition("=")[2], argv[1:]
    if not rest or rest[0].startswith("-"):
        return None
    return value, rest


def main() -> int:
    from app.core import child_programs

    child_programs.restore()
    if engine_start.prepare():
        return run_cli(sys.argv[1:])
    lead = leading_settings_dir(sys.argv[1:])
    if lead is not None:
        from app.automation import cli

        cli.settings_dir({"--settings-dir": lead[0]})
        return run_cli(lead[1])
    if len(sys.argv) > 1 and not sys.argv[1].startswith("-"):
        return run_cli(sys.argv[1:])
    if len(sys.argv) > 1 and sys.argv[1] in ("--help", "-h"):
        return run_cli(["help"])
    if len(sys.argv) > 1 and sys.argv[1] == "--version":
        return run_cli(["version"])
    if "--selfcheck" in sys.argv:
        return selfcheck()
    from app.core import runtime

    runtime.apply_switches(sys.argv[1:])
    from app.core import config

    data = config.data_dir()
    try:
        runtime.claim(data)
    except runtime.AlreadyRunning as err:
        print(err, file=sys.stderr)
        return 2
    runtime.start_logging(data)
    starting = engine_start.watch_start("formcad")
    watch_parent(data)
    bundled = os.path.join(resource_dir(), "frontend_dist")
    if os.path.isdir(bundled):
        os.environ.setdefault("FORMCAD_DIST", bundled)
    os.environ.setdefault("FORMCAD_DESKTOP", "1")
    import uvicorn

    from app.core import guard
    from app.main import app as fastapi_app

    if guard.stdout_mode():
        from app.core import window_key

        print(window_key.TOKEN_LINE + guard.TOKEN, flush=True)
        print(window_key.LINE + window_key.KEY, flush=True)
    port = int(os.environ.get("FORMCAD_PORT", "0") or 0)
    host = os.environ.get("FORMCAD_HOST", "127.0.0.1")
    if host.strip().lower() not in guard.LOOPBACK:
        print("[formCAD] warning: FORMCAD_HOST=%s makes the engine listen beyond this computer; it answers only requests whose Host is 127.0.0.1 or localhost" % host, file=sys.stderr, flush=True)
    server = uvicorn.Server(uvicorn.Config(fastapi_app, host=host, port=port, log_level="info"))
    announce_port(server, data)
    start_control(data, server)
    starting.set()
    try:
        server.run()
    finally:
        if os.environ.get("FORMCAD_CONTROL_PORT"):
            from app.automation import control

            if control.CURRENT is not None:
                control.CURRENT.stop()
        try:
            if json.loads((data / PORT_NAME).read_text(encoding="utf-8")).get("pid") == os.getpid():
                (data / PORT_NAME).unlink()
        except (OSError, ValueError, AttributeError):
            pass
        runtime.release(data)
    return 0 if server.started else 3


def leave(code) -> None:
    import atexit
    import threading

    threading._shutdown()
    atexit._run_exitfuncs()
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.flush()
        except (AttributeError, OSError, ValueError):
            pass
    os._exit(code if isinstance(code, int) else 0 if code is None else 1)


if __name__ == "__main__":
    import multiprocessing

    multiprocessing.freeze_support()
    leave(main())
