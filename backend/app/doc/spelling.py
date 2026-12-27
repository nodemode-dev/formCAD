"""Checks the spelling of words. Reads dictionaries in the open .dic and .aff form that the computer already has, and brings a small English list of its own for when there is none."""

import os
import re
import sys
import threading

MAX_BYTES = 30_000_000
WORD = re.compile(r"[^\W\d_]+(?:['\u2019][^\W\d_]+)*")
SHORT = 3
ABBREVIATIONS = set("typ dia dwg rev approx min max nom ref qty mat matl spec specs elev sect dim dims thk sch clr alum galv reinf conc struct mech elec arch bldg flr clg equip exist horiz vert misc req reqd int ext opp sim ctr ctrs incl excl assy fab hdwe mfr min nts tbd tba www com pdf cnc hvac hss pvc cpvc hdpe epdm mdf osb".split())
_lock = threading.Lock()
_cache: dict = {}


class SpellingError(Exception):
    pass


def _flags(text: str, mode: str) -> list:
    if mode == "long":
        return [text[i:i + 2] for i in range(0, len(text), 2)]
    if mode == "num":
        return [f for f in text.split(",") if f]
    return list(text)


def _condition(text: str, suffix: bool):
    if text in (".", ""):
        return None
    try:
        return re.compile(text + "$" if suffix else "^" + text)
    except re.error:
        return None


class Dictionary:
    def __init__(self, name: str = "", words=None):
        self.name = name
        self.words: dict = {}
        self.suffixes: dict = {}
        self.prefixes: dict = {}
        self.forbidden: set = set()
        self.simple = words is not None
        for w in words or ():
            self.words[w] = frozenset()

    @staticmethod
    def read(path: str) -> "Dictionary":
        """The dictionary of a .dic file with the word rules of the .aff file beside it."""
        out = Dictionary(os.path.splitext(os.path.basename(path))[0])
        aff = os.path.splitext(path)[0] + ".aff"
        for p in (path, aff):
            if os.path.isfile(p) and os.path.getsize(p) > MAX_BYTES:
                raise SpellingError("The dictionary %s is too large." % os.path.basename(p))
        raw = b""
        if os.path.isfile(aff):
            with open(aff, "rb") as fh:
                raw = fh.read()
        m = re.search(rb"^\s*SET\s+(\S+)", raw, re.M)
        enc = m.group(1).decode("ascii", "replace") if m else "utf-8"
        try:
            text = raw.decode(enc, "replace")
        except LookupError:
            enc, text = "latin-1", raw.decode("latin-1")
        mode = "char"
        bad = ""
        for line in text.splitlines():
            t = line.split()
            if len(t) < 2:
                continue
            if t[0] == "FLAG":
                mode = {"long": "long", "num": "num"}.get(t[1].lower(), "char")
            elif t[0] in ("ONLYINCOMPOUND", "FORBIDDENWORD", "NOSUGGEST") and t[0] == "FORBIDDENWORD":
                bad = t[1]
            elif t[0] in ("SFX", "PFX") and len(t) >= 5:
                add = t[3].split("/")[0]
                cut = "" if t[2] == "0" else t[2]
                add = "" if add == "0" else add
                table = out.suffixes if t[0] == "SFX" else out.prefixes
                table.setdefault(add, []).append((t[1], cut, _condition(t[4], t[0] == "SFX")))
        with open(path, "rb") as fh:
            rows = fh.read().decode(enc, "replace").splitlines()
        for row in rows[1:] if rows and rows[0].strip().isdigit() else rows:
            entry = row.split("\t")[0].strip()
            if not entry or entry.startswith("#"):
                continue
            word, _, fl = entry.partition("/")
            fl = frozenset(_flags(fl.split(" ")[0], mode))
            if bad and bad in fl:
                out.forbidden.add(word)
                continue
            out.words[word] = out.words[word] | fl if word in out.words else fl
        return out

    def _stem(self, word: str, extra=None) -> bool:
        have = self.words.get(word)
        if have is not None and (extra is None or extra in have):
            return True
        for n in range(0, len(word)):
            tail = word[n:]
            for flag, cut, cond in self.suffixes.get(tail, ()):
                base = word[:n] + cut
                have = self.words.get(base)
                if have is not None and flag in have and (extra is None or extra in have) and (cond is None or cond.search(base)):
                    return True
        return False

    def _exact(self, word: str) -> bool:
        if word in self.forbidden:
            return False
        if self.simple:
            return word in self.words or any(b in self.words for b in _plain_stems(word))
        if self._stem(word):
            return True
        for n in range(1, len(word)):
            for flag, cut, cond in self.prefixes.get(word[:n], ()):
                base = cut + word[n:]
                if (cond is None or cond.search(base)) and self._stem(base, flag):
                    return True
        return False

    def known(self, word: str) -> bool:
        w = word.replace("\u2019", "'")
        forms = [w]
        if w[:1].isupper():
            forms += [w.lower(), w.capitalize()]
        return any(self._exact(f) for f in dict.fromkeys(forms)) or (w.lower().endswith("'s") and self.known(w[:-2]))

    def suggest(self, word: str, limit: int = 6) -> list:
        low = word.lower().replace("\u2019", "'")
        letters = "abcdefghijklmnopqrstuvwxyz'"
        if not low.isascii():
            letters += "".join(sorted({c for c in low if not c.isascii()}))

        def near(w):
            cuts = [(w[:i], w[i:]) for i in range(len(w) + 1)]
            for a, b in cuts:
                if len(b) > 1:
                    yield a + b[1] + b[0] + b[2:]
            for a, b in cuts:
                if b:
                    yield a + b[1:]
            for a, b in cuts:
                for c in letters:
                    if b:
                        yield a + c + b[1:]
            for a, b in cuts:
                for c in letters:
                    yield a + c + b

        first = list(dict.fromkeys(x for x in near(low) if x and x != low and self.known(x)))
        if not first and len(low) <= 14:
            seen = set()
            for x in near(low):
                if len(first) >= limit:
                    break
                for y in _swaps(x, letters):
                    if y not in seen:
                        seen.add(y)
                        if self.known(y):
                            first.append(y)
                            if len(first) >= limit:
                                break
        first.sort(key=lambda x: (x[:1] != low[:1], abs(len(x) - len(low))))
        return [_dress(x, word) for x in first[:limit]]


def _swaps(w: str, letters: str):
    for i in range(len(w)):
        yield w[:i] + w[i + 1:]
        if i:
            yield w[:i - 1] + w[i] + w[i - 1] + w[i + 1:]
        for c in "aeiourstln":
            yield w[:i] + c + w[i:]


def _plain_stems(w: str):
    for tail, puts in (("'s", ("",)), ("ies", ("y",)), ("es", ("", "e")), ("s", ("",)), ("ied", ("y",)), ("ed", ("", "e")), ("ing", ("", "e")), ("ly", ("", "le")), ("er", ("", "e")), ("ers", ("", "e")), ("est", ("", "e")), ("ness", ("",)), ("ment", ("",))):
        if w.endswith(tail) and len(w) - len(tail) >= 3:
            base = w[: -len(tail)]
            for p in puts:
                yield base + p
            if tail in ("ed", "ing", "er", "ers") and base[-1] == base[-2]:
                yield base[:-1]
    for head in ("un", "re", "non", "pre", "sub"):
        if w.startswith(head) and len(w) - len(head) >= 4:
            yield w[len(head):]


def _dress(word: str, like: str) -> str:
    if like.isupper() and len(like) > 1:
        return word.upper()
    return word.capitalize() if like[:1].isupper() else word


def own_folder() -> str:
    from app.core import config

    return os.path.join(str(config.data_dir()), "dictionaries")


def folders() -> list:
    out = [own_folder()]
    home = os.path.expanduser("~")
    if sys.platform == "darwin":
        out += [os.path.join(home, "Library", "Spelling"), "/Library/Spelling", "/Applications/LibreOffice.app/Contents/Resources/extensions"]
    elif sys.platform == "win32":
        for key in ("ProgramFiles", "ProgramFiles(x86)"):
            if os.environ.get(key):
                out.append(os.path.join(os.environ[key], "LibreOffice", "share", "extensions"))
    else:
        out += ["/usr/share/hunspell", "/usr/share/myspell/dicts", "/usr/share/myspell", "/usr/lib/libreoffice/share/extensions"]
    return out


def available() -> dict:
    """Name to file of every dictionary on this computer; the user's own folder wins."""
    out: dict = {}
    for folder in folders():
        if not os.path.isdir(folder):
            continue
        for base, dirs, names in os.walk(folder):
            if base[len(folder):].count(os.sep) >= 2:
                dirs[:] = []
            for n in sorted(names):
                stem, ext = os.path.splitext(n)
                if ext.lower() == ".dic" and not stem.startswith("hyph") and os.path.isfile(os.path.join(base, stem + ".aff")):
                    out.setdefault(stem.replace("-", "_"), os.path.join(base, n))
    return out


def built_in() -> Dictionary:
    here = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "spelling", "en.txt")
    with open(here, "r", encoding="utf-8") as fh:
        return Dictionary("en", fh.read().split())


def load(name: str = "") -> Dictionary:
    found = available()
    want = str(name or "").strip().replace("-", "_")
    pick = ""
    if want:
        pick = next((k for k in found if k.lower() == want.lower()), "") or next((k for k in sorted(found) if k.lower().startswith(want.lower())), "")
        if not pick and want.lower() not in ("en", "english"):
            raise SpellingError('No dictionary "%s" on this computer. Put %s.dic and %s.aff into %s.' % (want, want, want, own_folder()))
    else:
        import locale

        here = (locale.getlocale()[0] or "").replace("-", "_").lower()
        pick = next((k for k in found if k.lower() == here), "") or next((k for k in ("en_US", "en_GB") if k in found), "") or next((k for k in sorted(found) if k.lower().startswith("en")), "")
    key = found.get(pick, "")
    with _lock:
        if key not in _cache:
            _cache.clear()
            _cache[key] = built_in()
            if key:
                trade = _cache[key]
                _cache[key] = Dictionary.read(key)
                if _cache[key].name.lower().startswith("en"):
                    for w in trade.words:
                        _cache[key].words.setdefault(w, frozenset())
        return _cache[key]


def _own_words_path() -> str:
    from app.core import config

    return os.path.join(str(config.data_dir()), "own-words.txt")


def own_words() -> set:
    try:
        with open(_own_words_path(), "r", encoding="utf-8") as fh:
            return {w.strip().casefold() for w in fh if w.strip()}
    except OSError:
        return set()


def add_own_word(word: str) -> None:
    from app.doc import container

    words = own_words() | {word.strip().casefold()}
    container.atomic_write(_own_words_path(), ("\n".join(sorted(words)) + "\n").encode("utf-8"), 0o600)


CODES = re.compile(r"\\[Ff][^;]*;|\\[HWQTCcAp][^;\\]*;|\\S([^;]*);|\\U\+[0-9A-Fa-f]{4}|\\M\+\w{5}|\\[PXNLlOoKk~{}\\]|%%[a-zA-Z]|%<.*?>%")


def spans(text: str) -> list:
    """The words of a text with their places; format codes and fields are left out."""
    bare = CODES.sub(lambda m: " " * len(m.group(0)), text)
    out = []
    for m in WORD.finditer(bare):
        a, b = m.span()
        if (a and (bare[a - 1].isdigit() or bare[a - 1] in "_@/\\.")) or (b < len(bare) and (bare[b].isdigit() or bare[b] in "_@/\\")):
            continue
        if b + 1 < len(bare) and bare[b] == "." and bare[b + 1].isalpha():
            continue
        out.append((a, b, m.group(0)))
    return out


def wrong(dic: Dictionary, word: str, own: set) -> bool:
    if word.isupper() and len(word) <= SHORT or len(word) < 2:
        return False
    low = word.casefold()
    return low not in ABBREVIATIONS and low not in own and not dic.known(word)
