import base64
import json
import os
import re
import tempfile
import threading
from pathlib import Path

from app.core import config

SERVICE = "FormCAD"
SEALED = b"fcs1:"
AAD = b"formcad-secret"
_held: dict[str, str] = {}
_asked: set[str] = set()
_lock = threading.RLock()


def _store():
    try:
        import keyring
        from keyring.backends import fail, null

        kr = keyring.get_keyring()
    except Exception:
        return None
    if isinstance(kr, (fail.Keyring, null.Keyring)) or getattr(kr, "priority", 1) <= 0:
        return None
    return kr


def _file(name: str) -> Path:
    safe = re.sub(r"[^A-Za-z0-9_.-]", "_", name)
    folder = config.data_dir() / "secrets"
    folder.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(folder, 0o700)
    except OSError:
        pass
    return folder / safe


def _file_read(name: str) -> str | None:
    try:
        return _file(name).read_text(encoding="utf-8") or None
    except OSError:
        return None


def _file_clear(name: str) -> None:
    for path in (_file(name), _sealed(name)):
        try:
            path.unlink()
        except OSError:
            pass


def _private_write(path: Path, data: bytes) -> None:
    fd, part = tempfile.mkstemp(dir=path.parent, prefix=".part-")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
        os.chmod(part, 0o600)
        os.replace(part, path)
    except BaseException:
        try:
            os.unlink(part)
        except OSError:
            pass
        raise


def _sealed(name: str) -> Path:
    path = _file(name)
    return path.with_name(path.name + ".key")


def _store_key() -> bytes:
    path = _file("x").with_name(".store-key")
    try:
        found = path.read_bytes()
        if len(found) == 32:
            return found
    except OSError:
        pass
    made = os.urandom(32)
    _private_write(path, made)
    return made


def _seal(path: Path, value: str) -> None:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    nonce = os.urandom(12)
    _private_write(path, SEALED + base64.b64encode(nonce + AESGCM(_store_key()).encrypt(nonce, value.encode("utf-8"), AAD)))


def _sealed_read(name: str) -> str | None:
    from cryptography.exceptions import InvalidTag
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    try:
        raw = _sealed(name).read_bytes()
        if not raw.startswith(SEALED):
            return None
        raw = base64.b64decode(raw[len(SEALED):])
        return AESGCM(_store_key()).decrypt(raw[:12], raw[12:], AAD).decode("utf-8") or None
    except (OSError, ValueError, InvalidTag):
        return None


def seal_plain() -> int:
    done = 0
    with _lock:
        for path in sorted(_file("x").parent.iterdir()):
            if path.name.startswith(".") or path.name.endswith(".key") or not path.is_file():
                continue
            try:
                value = path.read_text(encoding="utf-8")
                if value:
                    _seal(path.with_name(path.name + ".key"), value)
                path.unlink()
                done += 1
            except (OSError, ValueError):
                continue
    return done


def _index() -> dict:
    try:
        found = json.loads((config.data_dir() / "keys.json").read_text(encoding="utf-8"))
        return found if isinstance(found, dict) else {}
    except (OSError, ValueError):
        return {}


def _note(name: str, value: str | None) -> None:
    entry = {"last4": value[-4:] if len(value) >= 8 else ""} if value else None
    known = _index()
    if name in known and known[name] == entry:
        return
    try:
        _private_write(config.data_dir() / "keys.json", json.dumps({**known, name: entry}).encode("utf-8"))
    except OSError:
        pass


def where() -> dict:
    kr = _store()
    return {"store": "system" if kr else "file", "backend": type(kr).__name__ if kr else "encrypted file readable only by you"}


def _look(name: str) -> tuple[str | None, bool]:
    kr = _store()
    kept, answered = _sealed_read(name), True
    if kr and not kept:
        try:
            value = kr.get_password(SERVICE, name)
        except Exception:
            value, answered = None, False
        if value:
            return value, True
    kept = kept or _file_read(name)
    if kept and kr and answered:
        try:
            kr.set_password(SERVICE, name, kept)
            if kr.get_password(SERVICE, name) == kept:
                _file_clear(name)
        except Exception:
            pass
    return kept, answered


def get(name: str) -> str | None:
    with _lock:
        if name in _held:
            return _held[name]
        value, answered = _look(name)
        if value:
            _held[name] = value
        if value or answered:
            _note(name, value)
        return value


def summary(name: str) -> tuple[bool, str]:
    with _lock:
        if name in _held:
            value = _held[name]
            return True, value[-4:] if len(value) >= 8 else ""
        known = _index()
        if name not in known and name not in _asked:
            _asked.add(name)
            value = get(name)
            return bool(value), value[-4:] if value and len(value) >= 8 else ""
        entry = known.get(name)
        return isinstance(entry, dict), str(entry.get("last4", "")) if isinstance(entry, dict) else ""


def put(name: str, value: str) -> str:
    with _lock:
        kr = _store()
        kept = "file"
        if kr:
            try:
                kr.set_password(SERVICE, name, value)
                if kr.get_password(SERVICE, name) == value:
                    _file_clear(name)
                    kept = "system"
            except Exception:
                pass
        if kept == "file":
            _seal(_sealed(name), value)
            try:
                _file(name).unlink()
            except OSError:
                pass
        _held[name] = value
        _note(name, value)
        return kept


def delete(name: str) -> None:
    with _lock:
        kr = _store()
        if kr:
            try:
                kr.delete_password(SERVICE, name)
            except Exception:
                pass
        _file_clear(name)
        _held.pop(name, None)
        _note(name, None)
