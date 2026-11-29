import hashlib
import json
import os
import sys
import sysconfig
import traceback
import types

HERE = os.path.dirname(os.path.abspath(__file__))
LIMITS = json.loads(os.environ.get("FORMCAD_LIMITS") or "{}")
ENGINE_PORT = int(os.environ.get("FORMCAD_PORT") or 0)
WORKDIR = os.path.realpath(os.getcwd())
LOCAL = frozenset({"127.0.0.1", "::1", "localhost"})
SPAWNS = frozenset({"subprocess.Popen", "os.system", "os.exec", "os.posix_spawn", "os.spawn", "os.fork", "os.forkpty", "pty.spawn", "os.startfile"})
MUTATIONS = frozenset({"os.remove", "os.rename", "os.rmdir", "os.mkdir", "os.truncate", "os.chmod", "os.chown", "os.symlink", "os.link", "shutil.rmtree", "shutil.copyfile", "shutil.move", "os.utime", "os.mkfifo", "os.mknod"})
INTROSPECTION = frozenset({"gc.get_objects", "gc.get_referrers", "gc.get_referents", "sys.settrace", "sys.setprofile", "sys._current_frames", "sys.monitoring.register_callback"})
FUNCTION_STATE = frozenset({"__code__", "__defaults__", "__kwdefaults__"})
FLAGS = ("anyRead", "subprocess", "network", "native")
DENIED = "FormCAD blocked this macro from %s. Grant it to the macro in FormCAD if it is intended."
PATHLIKE = (str, bytes, os.PathLike)
WRITE_FLAGS = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND


def _real(path):
    try:
        return os.path.realpath(os.fsdecode(path))
    except (TypeError, ValueError):
        return ""


def _roots(values):
    return [_real(v) for v in values if v]


def _read_roots(grants):
    paths = set(sysconfig.get_paths().values())
    paths.update([sys.prefix, sys.base_prefix, sys.exec_prefix, HERE, WORKDIR, getattr(sys, "_MEIPASS", "")])
    paths.update(os.path.dirname(p) for p in sys.path if p)
    paths.update(p for p in sys.path if p)
    paths.update(["/dev", "/etc/localtime", "/usr/share/zoneinfo", "/usr/lib", "/lib", "/lib64", "/usr/local/lib", "/etc/ssl", "/etc/python3", os.environ.get("SystemRoot", "")])
    paths.update(grants.get("files", []))
    return _roots(paths)


def _write_roots(grants):
    paths = [WORKDIR, "/dev/null", "/dev/tty"] + list(grants.get("files", []))
    return _roots(paths)


def _guard(grants):
    flags = frozenset(k for k in FLAGS if grants.get(k))
    reads = tuple(_read_roots(grants))
    writes = tuple(_write_roots(grants))

    def real(path, realpath=os.path.realpath, fsdecode=os.fsdecode):
        try:
            return realpath(fsdecode(path))
        except (TypeError, ValueError):
            return ""

    def inside(path, roots, sep=os.sep):
        for root in roots:
            if path == root or path.startswith(root.rstrip(sep) + sep):
                return True
        return False

    def deny(what, error=PermissionError, text=DENIED):
        raise error(text % what)

    def writing(mode, bits, isinstance=isinstance, mask=WRITE_FLAGS):
        if isinstance(bits, int) and bits & mask:
            return True
        if isinstance(mode, str):
            for c in "wax+":
                if c in mode:
                    return True
        return False

    def readable(path, what, flags=flags, reads=reads, real=real, inside=inside, deny=deny, isinstance=isinstance, pathlike=PATHLIKE):
        if "anyRead" in flags or not isinstance(path, pathlike):
            return
        full = real(path)
        if full and (full.startswith("/proc") or full.startswith("/sys") or not inside(full, reads)):
            deny("%s %s" % (what, full))

    def hook(event, args, flags=flags, reads=reads, writes=writes, real=real, inside=inside, deny=deny, writing=writing, readable=readable,
             isinstance=isinstance, len=len, str=str, tuple=tuple, pathlike=PATHLIKE, function=types.FunctionType,
             local=LOCAL, spawns=SPAWNS, mutations=MUTATIONS, introspection=INTROSPECTION, state=FUNCTION_STATE, port=ENGINE_PORT):
        if event in introspection:
            deny("inspecting the interpreter")
        if event == "object.__setattr__" and len(args) > 1 and isinstance(args[0], function) and args[1] in state:
            deny("changing a function")
        if event in ("os.listdir", "os.scandir"):
            readable(args[0] if args else None, "listing")
            return
        if event == "open":
            path = real(args[0]) if args and isinstance(args[0], pathlike) else ""
            if not path:
                return
            if path.startswith("/proc") or path.startswith("/sys"):
                deny("reading %s" % path)
            if writing(args[1] if len(args) > 1 else None, args[2] if len(args) > 2 else None):
                if not inside(path, writes):
                    deny("writing %s" % path)
            elif "anyRead" not in flags and not inside(path, reads):
                deny("reading %s" % path)
            return
        if event in mutations:
            for item in args[:2]:
                if isinstance(item, pathlike):
                    path = real(item)
                    if path and not inside(path, writes):
                        deny("changing %s" % path)
            return
        if event in spawns:
            if "subprocess" not in flags:
                deny("starting another program")
            return
        if event == "import" and args and args[0] in ("ctypes", "_ctypes") and "native" not in flags:
            deny("loading native code")
        if event in ("ctypes.dlopen", "ctypes.dlsym", "ctypes.call_function") and "native" not in flags:
            deny("loading native code")
        if event in ("socket.connect", "socket.sendto", "socket.bind", "socket.getaddrinfo", "socket.gethostbyname"):
            if "network" in flags:
                return
            target = args[1] if len(args) > 1 else None
            if event in ("socket.gethostbyname", "socket.getaddrinfo"):
                host = target if isinstance(target, str) else (args[0] if args and isinstance(args[0], str) else "")
                if str(host).lower() in local:
                    return
                deny("looking up %s" % host)
            if isinstance(target, tuple) and target and str(target[0]) in local and (not port or event == "socket.bind" or target[1] == port):
                if event != "socket.bind":
                    return
            deny("using the network")

    return hook, readable


def _guarded_path(fn, readable):
    def call(path, *args, **kwargs):
        readable(path, "inspecting")
        return fn(path, *args, **kwargs)

    call.__name__ = fn.__name__
    return call


def _guard_path_functions(readable):
    os.stat = _guarded_path(os.stat, readable)
    for name in ("exists", "lexists", "isfile", "isdir", "islink", "getsize", "getmtime", "getatime", "getctime"):
        original = getattr(os.path, name, None)
        if original is not None:
            setattr(os.path, name, _guarded_path(original, readable))


def _limits(subprocess_granted):
    if os.name != "posix":
        return
    try:
        import resource
    except ImportError:
        return

    def put(name, value):
        if value is None:
            return
        try:
            limit = getattr(resource, name)
            soft, hard = resource.getrlimit(limit)
            value = int(value)
            if hard != resource.RLIM_INFINITY:
                value = min(value, hard)
            resource.setrlimit(limit, (value, value if hard == resource.RLIM_INFINITY else hard))
        except (ValueError, OSError, AttributeError):
            pass

    put("RLIMIT_CPU", LIMITS.get("cpuSeconds"))
    put("RLIMIT_AS", LIMITS.get("memoryBytes"))
    put("RLIMIT_FSIZE", LIMITS.get("fileBytes"))
    put("RLIMIT_NOFILE", LIMITS.get("openFiles"))
    put("RLIMIT_CORE", 0)
    if not subprocess_granted and LIMITS.get("processes") is not None:
        put("RLIMIT_NPROC", LIMITS.get("processes"))


def main():
    if len(sys.argv) < 2:
        sys.stderr.write("usage: _host.py macro.py\n")
        return 2
    macro = os.path.realpath(sys.argv[1])
    name = os.environ.get("FORMCAD_MACRO_NAME") or macro
    want = os.environ.get("FORMCAD_MACRO_SHA256", "")
    with open(macro, "rb") as fh:
        data = fh.read()
    if not want or hashlib.sha256(data).hexdigest() != want:
        sys.stderr.write("The macro does not match the reviewed hash; it was not run.\n")
        return 3
    for key in ("FORMCAD_MACRO_NAME", "FORMCAD_MACRO_SHA256"):
        os.environ.pop(key, None)
    if HERE not in sys.path:
        sys.path.insert(0, HERE)
    grants = json.loads(os.environ.get("FORMCAD_GRANTS") or "{}")
    _limits(bool(grants.get("subprocess")))
    _guard_path_functions(_guard(grants)[1])
    sys.addaudithook(_guard(grants)[0])
    del grants
    sys.argv = [name]
    try:
        code = compile(data, name, "exec")
        scope = {"__name__": "__main__", "__file__": name, "__builtins__": __builtins__}
        exec(code, scope)
    except SystemExit as err:
        code = err.code
        sys.stdout.flush()
        return code if isinstance(code, int) else (0 if code is None else 1)
    except BaseException:
        traceback.print_exc()
        return 1
    sys.stdout.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
