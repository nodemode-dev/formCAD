import http.client
import json
import os
import re
import shutil
import ssl
import struct
import subprocess
import tempfile
import time
import urllib.parse

from app.core import config

PREFIX = "Printer: "
OUTPUT = "printer"
SERVERS_FILE = "print-servers.json"
MAX_SERVERS = 32
MAX_COPIES = 999
TIMEOUT = 20
LIST_TTL = 30.0
IPP_SCHEMES = ("ipp", "ipps", "http", "https")

PS_ASCII_JSON = r"-join([char[]]($v|ConvertTo-Json -Compress)|ForEach-Object{if([int]$_ -gt 127){'\u{0:x4}' -f [int]$_}else{$_}})"

_listed = {"at": 0.0, "printers": []}


class PrintError(Exception):
    pass


def _run(argv, timeout=TIMEOUT, data=None):
    flags = 0x08000000 if os.name == "nt" else 0
    try:
        done = subprocess.run(argv, input=data, capture_output=True, timeout=timeout, creationflags=flags)
    except (OSError, subprocess.TimeoutExpired) as err:
        raise PrintError("%s could not run: %s" % (os.path.basename(argv[0]), err))
    return done


def _powershell():
    return shutil.which("powershell") or shutil.which("pwsh")


def system_printers():
    """The printers this computer's print system knows: CUPS on Linux and macOS (lpstat), the spooler on Windows."""
    if os.name == "nt":
        ps = _powershell()
        if not ps:
            return []
        done = _run([ps, "-NoProfile", "-NonInteractive", "-Command", "$v=Get-CimInstance Win32_Printer | Select-Object Name,Default;" + PS_ASCII_JSON])
        try:
            rows = json.loads(done.stdout.decode("utf-8", "replace") or "[]")
        except ValueError:
            return []
        rows = rows if isinstance(rows, list) else [rows]
        return [{"queue": str(r.get("Name", "")), "default": bool(r.get("Default")), "uri": ""} for r in rows if isinstance(r, dict) and r.get("Name")]
    lpstat = shutil.which("lpstat")
    if not lpstat:
        return []
    names = [ln.strip() for ln in _run([lpstat, "-e"]).stdout.decode("utf-8", "replace").splitlines() if ln.strip()]
    if not names:
        names = [ln.split()[0] for ln in _run([lpstat, "-a"]).stdout.decode("utf-8", "replace").splitlines() if ln.split()]
    said = _run([lpstat, "-d"]).stdout.decode("utf-8", "replace")
    default = said.split(":", 1)[1].strip() if ":" in said else ""
    return [{"queue": n, "default": n == default, "uri": ""} for n in names]


def clean_uri(uri):
    """An IPP print server's printer (ipp://, ipps://, http:// or https:// with a host and the printer's path), or on
    Windows a shared printer (\\\\server\\printer)."""
    text = str(uri or "").strip()
    if not text or len(text) > 512 or any(ord(c) < 32 for c in text):
        raise PrintError("A print server address is 1 to 512 characters.")
    if text.startswith("\\\\"):
        parts = [p for p in text[2:].split("\\") if p]
        if len(parts) != 2:
            raise PrintError("A shared printer reads \\\\server\\printer.")
        return text
    u = urllib.parse.urlsplit(text)
    if u.scheme.lower() not in IPP_SCHEMES or not u.hostname:
        raise PrintError("A print server address starts with ipp://, ipps://, http:// or https:// and names its host, for example ipp://192.168.1.20/ipp/print.")
    if u.query or u.fragment or u.username or u.password:
        raise PrintError("A print server address has no user name, password, query or fragment.")
    return text


def _servers_path():
    return os.path.join(config.data_dir(), SERVERS_FILE)


def servers():
    try:
        with open(_servers_path(), "r", encoding="utf-8") as fh:
            raw = json.load(fh)
    except (OSError, ValueError):
        return []
    out = []
    for r in raw if isinstance(raw, list) else []:
        try:
            name = str(r["name"]).strip()[:100]
            out.append({"name": name, "uri": clean_uri(r["uri"])})
        except (KeyError, TypeError, PrintError):
            continue
    return out[:MAX_SERVERS]


def _save_servers(rows):
    os.makedirs(os.path.dirname(_servers_path()), exist_ok=True)
    tmp = _servers_path() + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(rows, fh, indent=1, ensure_ascii=False)
    os.replace(tmp, _servers_path())
    _listed["at"] = 0.0


def add_server(name, uri):
    uri = clean_uri(uri)
    label = str(name or "").strip() or urllib.parse.urlsplit(uri).hostname or uri.strip("\\").replace("\\", " ")
    if len(label) > 100 or any(ord(c) < 32 for c in label):
        raise PrintError("A print server's name is 1 to 100 characters without control characters.")
    rows = [r for r in servers() if r["name"].casefold() != label.casefold()]
    if len(rows) >= MAX_SERVERS:
        raise PrintError("FormCAD keeps at most %d print servers." % MAX_SERVERS)
    rows.append({"name": label, "uri": uri})
    _save_servers(rows)
    return {"name": label, "uri": uri}


def remove_server(name):
    key = str(name or "").strip().casefold()
    rows = servers()
    kept = [r for r in rows if r["name"].casefold() != key]
    if len(kept) == len(rows):
        raise PrintError('No print server is named "%s".' % name)
    _save_servers(kept)


def printers(refresh=False):
    """Every printer a plot can go to, the system's and the print servers', named as plot devices, kept for 30 s."""
    now = time.monotonic()
    if refresh or now - _listed["at"] > LIST_TTL:
        try:
            found = system_printers()
        except PrintError:
            found = []
        rows = [{"name": PREFIX + p["queue"], "queue": p["queue"], "uri": "", "default": p["default"], "server": False} for p in found]
        rows += [{"name": PREFIX + s["name"], "queue": "", "uri": s["uri"], "default": False, "server": True} for s in servers()]
        _listed.update(at=now, printers=rows)
    return list(_listed["printers"])


def find(name):
    key = str(name or "").strip().casefold()
    return next((p for p in printers() if p["name"].casefold() == key), None)


def _ipp_attr(tag, name, value):
    return struct.pack(">BH", tag, len(name)) + name + struct.pack(">H", len(value)) + value


def print_job_request(printer_uri, title, copies, request_id=1):
    """An IPP/1.1 Print-Job request for one PDF document: the operation attributes, then copies as a job attribute."""
    body = struct.pack(">BBHI", 1, 1, 0x0002, request_id) + b"\x01"
    body += _ipp_attr(0x47, b"attributes-charset", b"utf-8")
    body += _ipp_attr(0x48, b"attributes-natural-language", b"en")
    body += _ipp_attr(0x45, b"printer-uri", printer_uri.encode("utf-8"))
    body += _ipp_attr(0x42, b"requesting-user-name", b"FormCAD")
    body += _ipp_attr(0x42, b"job-name", title.encode("utf-8")[:255])
    body += _ipp_attr(0x49, b"document-format", b"application/pdf")
    if copies > 1:
        body += b"\x02" + _ipp_attr(0x21, b"copies", struct.pack(">i", copies))
    return body + b"\x03"


def ipp_print(uri, pdf, title, copies):
    u = urllib.parse.urlsplit(uri)
    scheme = u.scheme.lower()
    secure = scheme in ("ipps", "https")
    port = u.port or (443 if scheme == "https" else 80 if scheme == "http" else 631)
    path = urllib.parse.quote(u.path, safe="/%:@!$&'()*+,;=") or "/ipp/print"
    printer_uri = urllib.parse.urlunsplit(("ipps" if secure else "ipp", u.netloc, path, "", ""))
    body = print_job_request(printer_uri, title, copies) + pdf
    conn = http.client.HTTPSConnection(u.hostname, port, timeout=60, context=ssl.create_default_context()) if secure else http.client.HTTPConnection(u.hostname, port, timeout=60)
    try:
        conn.request("POST", path, body=body, headers={"Content-Type": "application/ipp", "Content-Length": str(len(body))})
        res = conn.getresponse()
        answer = res.read(65536)
    except ssl.SSLCertVerificationError:
        raise PrintError("The print server's certificate could not be verified. Use its ipp:// address, or install its certificate.")
    except (OSError, http.client.HTTPException) as err:
        raise PrintError("The print server at %s did not answer: %s" % (u.hostname, err))
    finally:
        conn.close()
    if res.status != 200 or len(answer) < 8:
        raise PrintError("The print server at %s answered HTTP %d." % (u.hostname, res.status))
    status = struct.unpack(">H", answer[2:4])[0]
    if status >= 0x0100:
        raise PrintError("The print server at %s refused the job (IPP status 0x%04x)." % (u.hostname, status))
    return "Sent to %s." % u.hostname


def _ps_quoted(text):
    """A PowerShell single-quoted string; PowerShell reads the curly single quotes as quotes too."""
    return "'%s'" % re.sub("(['\u2018\u2019\u201a\u201b])", r"\1\1", text)


def _windows_error(done):
    try:
        said = json.loads(done.stdout.decode("utf-8", "replace"))
    except ValueError:
        said = done.stderr.decode("utf-8", "replace")
    said = said.strip() if isinstance(said, str) else ""
    if not said or said.startswith("#< CLIXML") or "\ufffd" in said:
        return "the print system refused the job"
    return said[:300]


def _windows_script(files, queue, copies, title):
    paths = ",".join(_ps_quoted(f) for f in files)
    return (
        "try{Add-Type -AssemblyName System.Drawing;"
        "$pages=@(%s);$i=0;"
        "$d=New-Object System.Drawing.Printing.PrintDocument;"
        "$d.PrinterSettings.PrinterName=%s;"
        "if(-not $d.PrinterSettings.IsValid){throw 'No such printer'};"
        "$d.PrinterSettings.Copies=%d;$d.DocumentName=%s;"
        "$d.add_PrintPage({param($s,$e);$img=[System.Drawing.Image]::FromFile($pages[$script:i]);"
        "$b=$e.PageBounds;$k=[Math]::Min($b.Width/$img.Width,$b.Height/$img.Height);"
        "$w=$img.Width*$k;$h=$img.Height*$k;$e.Graphics.DrawImage($img,($b.Width-$w)/2,($b.Height-$h)/2,$w,$h);$img.Dispose();"
        "$script:i++;$e.HasMorePages=($script:i -lt $pages.Count)});"
        "$d.OriginAtMargins=$false;$d.Print()}"
        "catch{$v=$_.Exception.Message;%s;exit 2}"
    ) % (paths, _ps_quoted(queue), copies, _ps_quoted(title), PS_ASCII_JSON)


def send(printer, pdf, pages_png, title, copies):
    """Sends a plot to a printer: to an IPP print server over HTTP, to a CUPS queue through lp (or lpr), or on Windows
    to a spooler printer as page images through the system's own printing. Returns a sentence for the job."""
    copies = max(1, min(MAX_COPIES, int(copies or 1)))
    title = (title or "FormCAD plot")[:200]
    uri = printer.get("uri") or ""
    if uri and not uri.startswith("\\\\"):
        return ipp_print(uri, pdf, title, copies)
    queue = uri or printer["queue"]
    with tempfile.TemporaryDirectory(prefix="formcad-print-") as tmp:
        if os.name == "nt":
            ps = _powershell()
            if not ps:
                raise PrintError("Windows PowerShell is needed to print and was not found.")
            files = []
            for n, data in enumerate(pages_png()):
                path = os.path.join(tmp, "page-%03d.png" % n)
                with open(path, "wb") as fh:
                    fh.write(data)
                files.append(path)
            done = _run([ps, "-NoProfile", "-NonInteractive", "-Command", _windows_script(files, queue, copies, title)], timeout=300)
            if done.returncode != 0:
                raise PrintError("Windows could not print to %s: %s" % (queue, _windows_error(done)))
            return "Sent to %s." % queue
        path = os.path.join(tmp, "plot.pdf")
        with open(path, "wb") as fh:
            fh.write(pdf)
        lp, lpr = shutil.which("lp"), shutil.which("lpr")
        if lp:
            argv = [lp, "-d", queue, "-n", str(copies), "-t", title, path]
        elif lpr:
            argv = [lpr, "-P", queue, "-#%d" % copies, "-T", title, path]
        else:
            raise PrintError("No print system (lp or lpr) was found on this computer.")
        done = _run(argv, timeout=120)
        if done.returncode != 0:
            raise PrintError("%s: %s" % (queue, done.stderr.decode("utf-8", "replace").strip()[:300] or "the print system refused the job"))
        return done.stdout.decode("utf-8", "replace").strip() or "Sent to %s." % queue
