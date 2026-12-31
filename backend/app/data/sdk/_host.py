import hashlib
import json
import os
import sys
import sysconfig
import traceback
import types

HERE = os.path.dirname(os.path.abspath(__file__))
LIMITS = json.loads(os.environ.get("FORMCAD_LIMITS") or "{}")
WORKDIR = os.path.realpath(os.getcwd())
WINDOWS = os.name == "nt"
LOCAL = frozenset({"127.0.0.1", "::1", "localhost"})
SPAWNS = frozenset({"subprocess.Popen", "os.system", "os.exec", "os.posix_spawn", "os.spawn", "os.fork", "os.forkpty", "pty.spawn", "os.startfile", "_winapi.CreateProcess"})
WRITES = {
    "os.remove": ((0,), (1,)), "os.rmdir": ((0,), (1,)), "os.mkdir": ((0,), (2,)), "os.chmod": ((0,), (2,)),
    "os.chown": ((0,), (3,)), "os.utime": ((0,), (3,)), "os.mkfifo": ((0,), (2,)), "os.mknod": ((0,), (3,)),
    "os.rename": ((0, 1), (2, 3)), "os.link": ((0, 1), (2, 3)), "os.symlink": ((0, 1), (-1, 2)),
    "os.truncate": ((0,), ()), "os.chflags": ((0,), ()), "os.setxattr": ((0,), ()), "os.removexattr": ((0,), ()),
    "shutil.rmtree": ((0,), ()), "shutil.copyfile": ((0, 1), ()), "shutil.move": ((0, 1), ()),
}
LOOKS = frozenset({"os.listdir", "os.scandir", "os.getxattr", "os.listxattr"})
LOOKUPS = frozenset({"socket.getaddrinfo", "socket.gethostbyname", "socket.gethostbyaddr"})
SOCKETS = frozenset({"socket.connect", "socket.sendto", "socket.bind"})
INTROSPECTION = frozenset({"gc.get_objects", "gc.get_referrers", "gc.get_referents", "sys.settrace", "sys.setprofile", "sys._current_frames",
                           "sys._current_exceptions", "sys._settraceallthreads", "sys._setprofileallthreads", "sys.monitoring.register_callback"})
FUNCTION_STATE = frozenset({"__code__", "__defaults__", "__kwdefaults__"})
NATIVE_MODULES = frozenset({"ctypes", "_ctypes", "_ctypes_test", "_testcapi", "_testinternalcapi", "_testmultiphase", "_testsinglephase",
                            "_testbuffer", "_testimportmultiple", "_testclinic", "_xxtestfuzz"})
KEPT_MODULES = frozenset({"posix", "nt", "_imp", "_signal", "_posixsubprocess"})
INFO = ("stat", "lstat", "access", "readlink", "statvfs", "pathconf", "getxattr", "listxattr", "_getfinalpathname", "_getvolumepathname", "_getdiskusage",
        "_path_exists", "_path_lexists", "_path_isdir", "_path_isfile", "_path_islink", "_path_isjunction", "_path_isdevdrive")
SPECIAL = frozenset({"create_builtin", "exec_builtin", "create_dynamic", "fork_exec", "signal"})
FLAGS = ("anyRead", "subprocess", "network", "native")
DENIED = "FormCAD blocked this macro from %s. Grant it to the macro in FormCAD if it is intended."
UNCHECKED = "using a path it could not check"
FAILED = "running a check that failed"
PLAIN = (str, bytes, int, bool, type(None))
WRITE_FLAGS = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND


def _posix_resolver(lstat, readlink, getcwd, islink, encoding, errors):
    def resolve(path, base="", lstat=lstat, readlink=readlink, getcwd=getcwd, islink=islink, encoding=encoding, errors=errors,
                type=type, str=str, bytes=bytes, oserror=OSError, anything=BaseException):
        try:
            if type(path) is bytes:
                path = path.decode(encoding, errors)
            if type(path) is not str or not path or "\x00" in path:
                return ""
            if path[0] != "/":
                path = (base or getcwd()) + "/" + path
            stack = path.split("/")[::-1]
            out = ""
            hops = 0
            while stack:
                name = stack.pop()
                if not name or name == ".":
                    continue
                if name == "..":
                    out = out.rpartition("/")[0]
                    continue
                here = out + "/" + name
                try:
                    mode = lstat(here).st_mode
                except oserror:
                    out = here
                    continue
                if not islink(mode):
                    out = here
                    continue
                hops += 1
                if hops > 40:
                    return ""
                target = readlink(here)
                if target[:1] == "/":
                    out = ""
                stack.extend(target.split("/")[::-1])
            return out or "/"
        except anything:
            return ""

    return resolve


def _nt_resolver(full, final, encoding, errors):
    def resolve(path, base="", full=full, final=final, encoding=encoding, errors=errors, type=type, str=str, bytes=bytes,
                oserror=OSError, anything=BaseException):
        try:
            if type(path) is bytes:
                path = path.decode(encoding, errors)
            if type(path) is not str or not path or "\x00" in path or base:
                return ""
            here = full(path)
            rest = ""
            while True:
                try:
                    done = final(here)
                    break
                except oserror:
                    head, sep, name = here.rpartition("\\")
                    if not sep or not name or not head:
                        return ""
                    rest = "\\" + name + rest
                    here = head + "\\" if head[-1:] == ":" else head
            if done[:8] == "\\\\?\\UNC\\":
                done = "\\\\" + done[8:]
            elif done[:4] == "\\\\?\\":
                done = done[4:]
            if rest:
                done = done.rstrip("\\") + rest
            return done.lower()
        except anything:
            return ""

    return resolve


def _fd_folder(fcntl, getpath, readlink, linux, encoding, errors):
    def folder(fd, fcntl=fcntl, getpath=getpath, readlink=readlink, linux=linux, encoding=encoding, errors=errors, type=type, int=int,
               blank=b"\0" * 1024, anything=BaseException):
        try:
            if type(fd) is not int or fd < 0:
                return ""
            if fcntl is not None and getpath:
                return fcntl(fd, getpath, blank).partition(b"\0")[0].decode(encoding, errors)
            if linux and readlink is not None:
                return readlink("/proc/self/fd/%d" % fd)
        except anything:
            return ""
        return ""

    return folder


def _checks(flags, reads, writes, libs, resolve, fd_folder, sep, windows, encoding, errors):
    def inside(full, roots, type=type, str=str):
        if type(full) is not str or not full:
            return False
        for root, prefix in roots:
            if full == root or full.startswith(prefix):
                return True
        return False

    def located(path, dir_fd=None, resolve=resolve, fd_folder=fd_folder, sep=sep, encoding=encoding, errors=errors,
                type=type, str=str, bytes=bytes, int=int, anything=BaseException):
        if type(path) is int:
            return fd_folder(path)
        if type(path) is bytes:
            try:
                path = path.decode(encoding, errors)
            except anything:
                return ""
        base = ""
        if type(dir_fd) is int and dir_fd >= 0 and type(path) is str and not path.startswith(sep):
            base = fd_folder(dir_fd)
            if not base:
                return ""
        return resolve(path, base)

    def system(full, windows=windows):
        if windows:
            return False
        for top in ("/proc", "/sys"):
            if full == top or full.startswith(top + "/"):
                return True
        return False

    def reading(path, dir_fd=None, what="reading", flags=flags, reads=reads, located=located, inside=inside, system=system, unchecked=UNCHECKED):
        if path is None:
            path = "."
        full = located(path, dir_fd)
        if not full:
            return unchecked
        if system(full) or ("anyRead" not in flags and not inside(full, reads)):
            return "%s %s" % (what, full)
        return ""

    def writing(path, dir_fd=None, what="changing", writes=writes, located=located, inside=inside, system=system, unchecked=UNCHECKED):
        full = located(path, dir_fd)
        if not full:
            return unchecked
        if system(full) or not inside(full, writes):
            return "%s %s" % (what, full)
        return ""

    def native(name, origin, flags=flags, libs=libs, resolve=resolve, inside=inside, blocked=NATIVE_MODULES, type=type, str=str):
        if "native" in flags:
            return ""
        if type(name) is not str or name.rpartition(".")[2] in blocked:
            return "loading native code"
        if origin is None:
            return ""
        if not inside(resolve(origin), libs):
            return "loading native code"
        return ""

    return inside, located, system, reading, writing, native


def _judge(flags, reading, writing, guarded_codes, guarded_objects):
    def opened(args, reading=reading, writing=writing, mask=WRITE_FLAGS, type=type, len=len, int=int, str=str):
        target = args[0] if args else None
        if type(target) is int:
            return ""
        mode = args[1] if len(args) > 1 else None
        bits = args[2] if len(args) > 2 else None
        changes = type(bits) is int and bits & mask
        if type(mode) is str:
            for c in "wax+":
                if c in mode:
                    changes = True
        if changes:
            return writing(target, None, "writing")
        return reading(target)

    def changed(event, args, writing=writing, table=WRITES, plain=PLAIN, type=type, len=len, bool=bool):
        indexes, fds = table[event]
        at = 0
        for spot in indexes:
            item = args[spot] if spot < len(args) else None
            fd = args[fds[at]] if at < len(fds) and 0 <= fds[at] < len(args) else None
            at += 1
            if item is None or type(item) is bool:
                continue
            if type(item) not in plain:
                if event[:7] == "shutil.":
                    continue
                return "changing a path it could not check"
            why = writing(item, fd)
            if why:
                return why
        return ""

    def host_name(value, type=type, str=str, bytes=bytes, anything=BaseException):
        if type(value) is str:
            return value.lower()
        if type(value) is bytes:
            try:
                return value.decode("ascii").lower()
            except anything:
                return ""
        return ""

    def networked(event, args, flags=flags, host_name=host_name, local=LOCAL, lookups=LOOKUPS):
        if "network" in flags:
            return ""
        if event in lookups:
            host = args[0] if args else None
            if host is None and event == "socket.getaddrinfo":
                return ""
            name = host_name(host)
            if name in local:
                return ""
            return "looking up %s" % (name or "a host name")
        return "using the network"

    def framed(frame, codes=guarded_codes):
        depth = 0
        while frame is not None and depth < 10000:
            if frame.f_code in codes:
                return "inspecting the interpreter"
            frame = frame.f_back
            depth += 1
        return ""

    def judge(event, args, flags=flags, reading=reading, opened=opened, changed=changed, networked=networked, framed=framed,
              guarded=guarded_objects, introspection=INTROSPECTION, state=FUNCTION_STATE, function=types.FunctionType, writes=WRITES,
              looks=LOOKS, spawns=SPAWNS, native_modules=NATIVE_MODULES, sockets=SOCKETS, lookups=LOOKUPS, type=type, len=len, id=id, str=str):
        if event == "object.__getattr__":
            if len(args) > 1 and args[1] != "f_code" and id(args[0]) in guarded:
                return "inspecting the interpreter"
            return ""
        if event == "open":
            return opened(args)
        if event in writes:
            return changed(event, args)
        if event in looks:
            return reading(args[0] if args else None, None, "listing")
        if event == "sys._getframe":
            return framed(args[0] if args else None)
        if event in introspection:
            return "inspecting the interpreter"
        if event == "object.__setattr__":
            if len(args) > 1 and (id(args[0]) in guarded or (type(args[0]) is function and args[1] in state)):
                return "changing a function"
            return ""
        if event in spawns:
            return "" if "subprocess" in flags else "starting another program"
        if event == "import":
            if args and type(args[0]) is str and args[0] in native_modules and "native" not in flags:
                return "loading native code"
            return ""
        if event in ("ctypes.dlopen", "ctypes.dlsym", "ctypes.call_function"):
            return "" if "native" in flags else "loading native code"
        if event in sockets or event in lookups:
            return networked(event, args)
        return ""

    def hook(event, args, judge=judge, error=PermissionError, text=DENIED, failed=FAILED, anything=BaseException):
        try:
            why = judge(event, args)
        except anything:
            why = failed
        if why:
            problem = error(text % why)
            judge = error = text = None
            raise problem

    return hook, (opened, changed, host_name, networked, framed, judge, hook)


def _vault(table, reading, writing, native, flags, namespace, kept_modules):
    def keep(table=table, reading=reading, writing=writing, native=native, flags=flags, namespace=namespace, kept=KEPT_MODULES,
             kept_modules=kept_modules, plain=PLAIN, info=frozenset(INFO + ("open",)), mask=WRITE_FLAGS, failed=FAILED, type=type, str=str, int=int, tuple=tuple, dict=dict, len=len, id=id, closing=GeneratorExit, anything=BaseException):
        reply = None
        while True:
            try:
                request = yield reply
                reply = (None, failed)
                if type(request) is not tuple or len(request) != 3 or type(request[0]) is not str or request[0] not in table:
                    continue
                name, args, options = request
                if type(args) is not tuple or type(options) is not dict:
                    continue
                extra = None
                if name in info:
                    if not args or type(args[0]) not in plain:
                        continue
                    clean = True
                    for key in options:
                        if type(key) is not str or type(options[key]) not in plain:
                            clean = False
                    if not clean:
                        continue
                    dir_fd = options.get("dir_fd")
                    if name == "open":
                        bits = args[1] if len(args) > 1 else options.get("flags")
                        if dir_fd is None:
                            why = ""
                        elif type(bits) is int and bits & mask:
                            why = writing(args[0], dir_fd, "writing")
                        else:
                            why = reading(args[0], dir_fd)
                    else:
                        why = "" if type(args[0]) is int and dir_fd is None else reading(args[0], dir_fd, "inspecting")
                elif name == "create_builtin":
                    why = "" if len(args) == 1 and type(args[0]) is str and args[0] not in kept else "replacing a system module"
                    extra = namespace(name=args[0]) if not why else None
                elif name == "exec_builtin":
                    why = "replacing a system module" if len(args) != 1 or id(args[0]) in kept_modules else ""
                elif name == "create_dynamic":
                    why = native(args[0], args[1]) if len(args) == 2 else "loading native code"
                    extra = namespace(name=args[0], origin=args[1]) if not why else None
                elif name == "fork_exec":
                    why = "" if "subprocess" in flags else "starting another program"
                else:
                    why = ""
                reply = (None, why) if why else (table[name], extra)
            except closing:
                return
            except anything:
                reply = (None, failed)

    vault = keep()
    next(vault)
    return vault, keep.__code__


def _wrappers(vault, lock, strip, fspath):
    def call(*args, _name="", _vault=vault, _lock=lock, _strip=strip, _fspath=fspath, _error=PermissionError, _text=DENIED,
             _plain=PLAIN, _quiet=False, _type=type, _anything=BaseException, **options):
        failure = result = None
        try:
            if args and _type(args[0]) not in _plain:
                args = (_fspath(args[0]),) + args[1:]
            with _lock:
                verdict = _vault.send((_name, args, options))
            if verdict[0] is not None:
                result = verdict[0](*args, **options)
            elif _quiet:
                result = False
            else:
                failure = _error(_text % verdict[1])
        except _anything as err:
            failure = err
        verdict = _vault = _lock = None
        if failure is None:
            return result
        _strip(failure)
        raise failure

    def special(*args, _name="", _vault=vault, _lock=lock, _strip=strip, _error=PermissionError, _text=DENIED, _getattr=getattr,
                _anything=BaseException, **options):
        failure = result = None
        try:
            ask = args
            if _name == "create_builtin":
                ask = (_getattr(args[0], "name", None),) if args else ()
            elif _name == "create_dynamic":
                ask = (_getattr(args[0], "name", None), _getattr(args[0], "origin", None)) if args else ()
            with _lock:
                verdict = _vault.send((_name, ask, {}))
            if verdict[0] is None:
                failure = _error(_text % verdict[1])
            elif verdict[1] is not None:
                result = verdict[0](verdict[1], *args[1:], **options)
            else:
                result = verdict[0](*args, **options)
        except _anything as err:
            failure = err
        verdict = _vault = _lock = None
        if failure is None:
            return result
        _strip(failure)
        raise failure

    def make(name, original):
        base = special if name in SPECIAL else call
        made = types.FunctionType(base.__code__, base.__globals__, getattr(original, "__name__", name))
        settings = dict(base.__kwdefaults__, _name=name)
        if base is call:
            settings["_quiet"] = name.startswith("_path_")
        made.__kwdefaults__ = settings
        made.__doc__ = getattr(original, "__doc__", None)
        return made

    return make, (call.__code__, special.__code__)


def _signal_shim(install, framed):
    def signal(signalnum, handler, _install=install, _framed=framed, _callable=callable):
        if _callable(handler):
            def shim(signum, frame, _handler=handler, _framed=_framed):
                if _framed(frame):
                    frame = None
                return _handler(signum, frame)

            return _install(signalnum, shim)
        return _install(signalnum, handler)

    return signal


def _stripper():
    def strip(err, with_traceback=BaseException.with_traceback, context=BaseException.__dict__["__context__"].__set__,
              cause=BaseException.__dict__["__cause__"].__set__, anything=BaseException):
        try:
            with_traceback(err, None)
            context(err, None)
            cause(err, None)
        except anything:
            pass

    return strip


def _roots(resolve, values, sep):
    found = []
    for value in values:
        full = resolve(value) if value else ""
        if full and (full, full.rstrip(sep) + sep) not in found:
            found.append((full, full.rstrip(sep) + sep))
    return tuple(found)


def _read_paths(grants):
    paths = set(sysconfig.get_paths().values())
    paths.update([sys.prefix, sys.base_prefix, sys.exec_prefix, HERE, WORKDIR, getattr(sys, "_MEIPASS", "")])
    paths.update(os.path.dirname(p) for p in sys.path if p)
    paths.update(p for p in sys.path if p)
    paths.update(["/dev", "/etc/localtime", "/usr/share/zoneinfo", "/usr/lib", "/lib", "/lib64", "/usr/local/lib", "/etc/ssl", "/etc/python3", os.environ.get("SystemRoot", "")])
    paths.update(grants.get("files", []))
    return sorted(p for p in paths if p)


def _write_paths(grants):
    return [WORKDIR, "/dev/null", "/dev/tty"] + list(grants.get("files", []))


def _library_paths():
    paths = set(sysconfig.get_paths().values())
    paths.update([sys.prefix, sys.base_prefix, sys.exec_prefix, getattr(sys, "_MEIPASS", "")])
    paths.update(p for p in sys.path if p and os.path.realpath(p) != WORKDIR)
    return sorted(p for p in paths if p)


def _swap(originals, replacements):
    pairs = {id(original): (original, replacements[name]) for name, original in originals.items()}
    for module in list(sys.modules.values()):
        space = getattr(module, "__dict__", None)
        if not isinstance(space, dict):
            continue
        for key, value in list(space.items()):
            pair = pairs.get(id(value))
            if pair is not None and value is pair[0]:
                space[key] = pair[1]
    for key in ("supports_dir_fd", "supports_fd", "supports_follow_symlinks", "supports_effective_ids"):
        group = getattr(os, key, None)
        if isinstance(group, set):
            for item in list(group):
                pair = pairs.get(id(item))
                if pair is not None and item is pair[0]:
                    group.discard(item)
                    group.add(pair[1])


def _resolver(native_module, encoding, errors):
    import stat

    if WINDOWS:
        return _nt_resolver(native_module._getfullpathname, native_module._getfinalpathname, encoding, errors), "\\"
    return _posix_resolver(native_module.lstat, native_module.readlink, native_module.getcwd, stat.S_ISLNK, encoding, errors), "/"


def _originals(native_module):
    import _imp
    import _signal

    found = {name: (getattr(native_module, name), native_module) for name in INFO + ("open",) if callable(getattr(native_module, name, None))}
    for name, home in (("create_builtin", _imp), ("exec_builtin", _imp), ("create_dynamic", _imp), ("signal", _signal)):
        found[name] = (getattr(home, name), home)
    try:
        import _posixsubprocess
    except ImportError:
        _posixsubprocess = None
    if _posixsubprocess is not None:
        found["fork_exec"] = (_posixsubprocess.fork_exec, _posixsubprocess)
    kept = frozenset(id(m) for m in (native_module, _imp, _signal, _posixsubprocess) if m is not None)
    return found, kept


def _install(grants):
    import _thread

    try:
        import fcntl
    except ImportError:
        fcntl = None
    native_module = sys.modules["nt" if WINDOWS else "posix"]
    encoding, errors = sys.getfilesystemencoding(), sys.getfilesystemencodeerrors()
    resolve, sep = _resolver(native_module, encoding, errors)
    fd_folder = _fd_folder(getattr(fcntl, "fcntl", None), getattr(fcntl, "F_GETPATH", 0), getattr(native_module, "readlink", None),
                           sys.platform.startswith("linux"), encoding, errors)
    flags = frozenset(k for k in FLAGS if grants.get(k))
    reads = _roots(resolve, _read_paths(grants), sep)
    writes = _roots(resolve, _write_paths(grants), sep)
    libs = _roots(resolve, _library_paths(), sep)
    checks = _checks(flags, reads, writes, libs, resolve, fd_folder, sep, WINDOWS, encoding, errors)
    reading, writing, native = checks[3], checks[4], checks[5]

    found, kept_modules = _originals(native_module)
    originals = {name: pair[0] for name, pair in found.items()}
    vault, vault_code = _vault(dict(originals), reading, writing, native, flags, types.SimpleNamespace, kept_modules)
    make, wrapper_codes = _wrappers(vault, _thread.RLock(), _stripper(), native_module.fspath)
    replacements = {name: make(name, original) for name, original in originals.items()}

    codes = {resolve.__code__, fd_folder.__code__, vault_code, *wrapper_codes, *(f.__code__ for f in checks)}
    guarded = {id(vault), *(id(f) for f in replacements.values())}
    hook, parts = _judge(flags, reading, writing, codes, guarded)
    codes.update(f.__code__ for f in parts)
    replacements["signal"] = _signal_shim(replacements["signal"], parts[4])
    guarded.add(id(replacements["signal"]))

    for name, (original, home) in found.items():
        setattr(home, name, replacements[name])
    _swap(originals, replacements)
    sys.addaudithook(hook)


def _limit(name, value):
    if value is None or os.name != "posix":
        return
    try:
        import resource

        limit = getattr(resource, name)
        soft, hard = resource.getrlimit(limit)
        value = int(value)
        if hard != resource.RLIM_INFINITY:
            value = min(value, hard)
        resource.setrlimit(limit, (value, value if hard == resource.RLIM_INFINITY else hard))
    except (ImportError, ValueError, OSError, AttributeError):
        pass


def _no_processes(subprocess_granted):
    return not subprocess_granted and LIMITS.get("processes") is not None


def _limits(subprocess_granted):
    _limit("RLIMIT_CPU", LIMITS.get("cpuSeconds"))
    _limit("RLIMIT_AS", LIMITS.get("memoryBytes"))
    _limit("RLIMIT_FSIZE", LIMITS.get("fileBytes"))
    _limit("RLIMIT_NOFILE", LIMITS.get("openFiles"))
    _limit("RLIMIT_CORE", 0)
    if _no_processes(subprocess_granted) and not sys.platform.startswith("linux"):
        _limit("RLIMIT_NPROC", LIMITS.get("processes"))


def _channel():
    if os.environ.get("FORMCAD_PIPE") != "1":
        return None
    try:
        source = sys.stdin.fileno()
    except (AttributeError, OSError, ValueError):
        source = 0
    reader, writer = os.dup(source), os.dup(1)
    output = os.open(os.path.join(WORKDIR, ".stdout"), os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_BINARY", 0), 0o600)
    os.dup2(output, 1)
    os.close(output)
    empty = os.open(os.devnull, os.O_RDONLY)
    for given in {0, source}:
        os.dup2(empty, given)
    os.close(empty)
    os.environ.pop("FORMCAD_PIPE", None)
    os.environ["FORMCAD_CHANNEL"] = "%d,%d" % (reader, writer)
    return writer


def _confine(grants):
    if not sys.platform.startswith("linux"):
        return {}
    if HERE not in sys.path:
        sys.path.insert(0, HERE)
    import _confine

    flags = frozenset(k for k in FLAGS if grants.get(k))
    wanted = _no_processes(bool(grants.get("subprocess")))
    report = _confine.linux(_read_paths(grants), _write_paths(grants), flags, wanted)
    sys.modules.pop("_confine", None)
    if wanted and not report.get("processes"):
        _limit("RLIMIT_NPROC", LIMITS.get("processes"))
    return report


def _hello(writer, confined):
    if writer is None:
        return True
    line = (json.dumps({"hello": {"confined": confined}}) + "\n").encode("utf-8")
    while line:
        line = line[os.write(writer, line):]
    reader = int(os.environ["FORMCAD_CHANNEL"].split(",")[0])
    answer = b""
    while not answer.endswith(b"\n") and len(answer) < 256:
        part = os.read(reader, 1)
        if not part:
            break
        answer += part
    try:
        return json.loads(answer.decode("utf-8")) == {"go": True}
    except ValueError:
        return False


def main():
    if len(sys.argv) < 2:
        sys.stderr.write("usage: _host.py macro.py\n")
        return 2
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    writer = _channel()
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
    confined = _confine(grants)
    _install(grants)
    if not _hello(writer, confined):
        sys.stderr.write("FormCAD did not start the macro; it was not run.\n")
        return 4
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
