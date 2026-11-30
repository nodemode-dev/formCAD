import os
import sys

EXECUTE, WRITE_FILE, READ_FILE, READ_DIR = 1, 2, 4, 8
REFER, TRUNCATE, IOCTL_DEV = 1 << 13, 1 << 14, 1 << 15
FS_V1 = (1 << 13) - 1
FILE_ONLY = EXECUTE | WRITE_FILE | READ_FILE | TRUNCATE | IOCTL_DEV
NET_BIND, NET_CONNECT = 1, 2
SCOPE_ABSTRACT_UNIX, SCOPE_SIGNAL = 1, 2
CREATE, ADD_RULE, RESTRICT = 444, 445, 446
PATH_BENEATH = 1
NO_NEW_PRIVS, SET_SECCOMP, FILTER_MODE = 38, 22, 2
ARCHES = {
    "x86_64": {"arch": 0xC000003E, "socket": 41, "clone": 56, "forks": (57, 58)},
    "aarch64": {"arch": 0xC00000B7, "socket": 198, "clone": 220, "forks": ()},
}
IO_URING_SETUP, CLONE3 = 425, 435
CLONE_THREAD = 0x00010000
LOAD, JUMP_EQUAL, JUMP_AT_LEAST, JUMP_BITS, RETURN = 0x20, 0x15, 0x35, 0x45, 0x06
DENY, NO_CALL, ALLOW = 0x00050000 | 1, 0x00050000 | 38, 0x7FFF0000
LINUX_READS = ("/etc/ld.so.cache", "/etc/ld.so.conf", "/etc/ld.so.conf.d", "/etc/hosts", "/etc/nsswitch.conf", "/etc/host.conf",
               "/etc/gai.conf", "/etc/localtime", "/proc/self", "/sys/devices/system/cpu")
PROGRAM_READS = ("/bin", "/sbin", "/usr", "/etc", "/lib", "/lib64")


def nothing(note: str = "") -> dict:
    return {"system": "none", "files": False, "network": False, "programs": False, "note": note}


def _rights(abi: int) -> int:
    rights = FS_V1
    if abi >= 2:
        rights |= REFER
    if abi >= 3:
        rights |= TRUNCATE
    if abi >= 5:
        rights |= IOCTL_DEV
    return rights


def _syscall(ctypes, libc, *args):
    return libc.syscall(*[a if isinstance(a, ctypes.c_long) else ctypes.c_long(a or 0) for a in args])


def _add(ctypes, libc, ruleset: int, path: str, wanted: int) -> bool:
    class Beneath(ctypes.Structure):
        _pack_ = 1
        _fields_ = [("allowed_access", ctypes.c_uint64), ("parent_fd", ctypes.c_int32)]

    try:
        fd = os.open(path, os.O_PATH | os.O_CLOEXEC)
    except (OSError, AttributeError):
        return False
    try:
        import stat

        if not stat.S_ISDIR(os.fstat(fd).st_mode):
            wanted &= FILE_ONLY
        if not wanted:
            return False
        rule = Beneath(wanted, fd)
        return _syscall(ctypes, libc, ADD_RULE, ruleset, PATH_BENEATH, ctypes.addressof(rule), 0) == 0
    finally:
        os.close(fd)


def _landlock(ctypes, libc, reads: list, writes: list, flags: frozenset) -> dict:
    abi = _syscall(ctypes, libc, CREATE, 0, 0, 1)
    if abi < 1:
        return nothing("This system has no Landlock; the macro runs as a separate process with the in-process checks only.")
    rights = _rights(abi)
    handled = rights if "subprocess" not in flags else rights & ~EXECUTE
    if "anyRead" in flags:
        handled &= ~(READ_FILE | READ_DIR)
    net = NET_BIND | NET_CONNECT if abi >= 4 and "network" not in flags else 0
    scoped = (SCOPE_SIGNAL | (0 if "network" in flags else SCOPE_ABSTRACT_UNIX)) if abi >= 6 else 0

    class Attr(ctypes.Structure):
        _fields_ = [("fs", ctypes.c_uint64), ("net", ctypes.c_uint64), ("scoped", ctypes.c_uint64)]

    attr = Attr(handled, net, scoped)
    size = 8 if abi < 4 else (16 if abi < 6 else 24)
    ruleset = _syscall(ctypes, libc, CREATE, ctypes.addressof(attr), size, 0)
    if ruleset < 0:
        return nothing("The system refused a Landlock rule set; the macro runs with the in-process checks only.")
    try:
        read_rights = (READ_FILE | READ_DIR) & handled
        extra = list(LINUX_READS) + (list(PROGRAM_READS) if "subprocess" in flags else [])
        for path in list(reads) + extra:
            if read_rights:
                _add(ctypes, libc, ruleset, path, read_rights)
        for path in writes:
            _add(ctypes, libc, ruleset, path, handled & ~EXECUTE)
        if libc.prctl(NO_NEW_PRIVS, 1, 0, 0, 0) != 0:
            return nothing("The system refused to fix the macro's privileges; the macro runs with the in-process checks only.")
        if _syscall(ctypes, libc, RESTRICT, ruleset, 0) != 0:
            return nothing("The system refused the Landlock rules; the macro runs with the in-process checks only.")
    finally:
        os.close(ruleset)
    return {"system": "landlock", "files": True, "network": bool(net), "programs": "subprocess" not in flags, "note": "Landlock ABI %d" % abi}


def _assemble(steps: list) -> list:
    places, count = {}, 0
    for step in steps:
        if isinstance(step, str):
            places[step] = count
        else:
            count += 1
    rows = []
    for step in [s for s in steps if not isinstance(s, str)]:
        code, yes, no, value = step
        here = len(rows) + 1
        rows.append((code, places[yes] - here if yes else 0, places[no] - here if no else 0, value))
    return rows


def _rules(calls: dict, network: bool, processes: bool) -> list:
    steps = [(LOAD, None, None, 4), (JUMP_EQUAL, None, "deny", calls["arch"]), (LOAD, None, None, 0), (JUMP_AT_LEAST, "deny", None, 0x40000000)]
    if network:
        steps += [(JUMP_EQUAL, "deny", None, calls["socket"]), (JUMP_EQUAL, "deny", None, IO_URING_SETUP)]
    if not processes:
        return _assemble(steps + [(RETURN, None, None, ALLOW), "deny", (RETURN, None, None, DENY)])
    steps += [(JUMP_EQUAL, "deny", None, number) for number in calls["forks"]]
    steps += [(JUMP_EQUAL, "no call", None, CLONE3), (JUMP_EQUAL, "clone", None, calls["clone"]), (RETURN, None, None, ALLOW)]
    steps += ["clone", (LOAD, None, None, 16), (JUMP_BITS, "thread", "deny", CLONE_THREAD), "thread", (RETURN, None, None, ALLOW)]
    return _assemble(steps + ["deny", (RETURN, None, None, DENY), "no call", (RETURN, None, None, NO_CALL)])


def _seccomp(ctypes, libc, network: bool, processes: bool) -> bool:
    calls = ARCHES.get(os.uname().machine)
    if calls is None or not (network or processes):
        return False
    program = _rules(calls, network, processes)

    class Filter(ctypes.Structure):
        _fields_ = [("code", ctypes.c_uint16), ("jt", ctypes.c_uint8), ("jf", ctypes.c_uint8), ("k", ctypes.c_uint32)]

    class Program(ctypes.Structure):
        _fields_ = [("len", ctypes.c_ushort), ("filter", ctypes.POINTER(Filter))]

    table = (Filter * len(program))(*[Filter(*row) for row in program])
    prog = Program(len(program), ctypes.cast(table, ctypes.POINTER(Filter)))
    if libc.prctl(NO_NEW_PRIVS, 1, 0, 0, 0) != 0:
        return False
    return libc.prctl(SET_SECCOMP, FILTER_MODE, ctypes.addressof(prog), 0, 0) == 0


def _forget_ctypes() -> None:
    for name in [n for n in sys.modules if n == "ctypes" or n.startswith("ctypes.") or n == "_ctypes"]:
        sys.modules.pop(name, None)


def linux(reads: list, writes: list, flags: frozenset, processes: bool = False) -> dict:
    if not sys.platform.startswith("linux"):
        return nothing()
    try:
        import ctypes
    except ImportError:
        return nothing("This Python has no ctypes; the macro runs with the in-process checks only.")
    try:
        libc = ctypes.CDLL(None, use_errno=True)
        libc.syscall.restype = ctypes.c_long
        libc.prctl.restype = ctypes.c_int
        libc.prctl.argtypes = [ctypes.c_int, ctypes.c_ulong, ctypes.c_ulong, ctypes.c_ulong, ctypes.c_ulong]
        report = {**_landlock(ctypes, libc, reads, writes, flags), "processes": False}
        network = "network" not in flags
        if _seccomp(ctypes, libc, network, processes):
            system = report["system"] if report["system"] != "none" else "seccomp"
            report = {**report, "network": report["network"] or network, "processes": processes, "system": system}
        return report
    except Exception:
        return nothing("Confining the macro process failed; the macro runs with the in-process checks only.")
    finally:
        _forget_ctypes()
