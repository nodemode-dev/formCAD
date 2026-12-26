import datetime
import hashlib
import ipaddress
import os
import socket
import ssl
from pathlib import Path

LOOPBACK = ("127.0.0.1", "::1")
NO_CHECK_TIME = 0x200000


def fingerprint(pem: str) -> str:
    der = ssl.PEM_cert_to_DER_cert(pem)
    return hashlib.sha256(der).hexdigest()


def _covers(pem: str, hosts: list) -> bool:
    from cryptography import x509

    cert = x509.load_pem_x509_certificate(pem.encode())
    try:
        san = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    except x509.ExtensionNotFound:
        return False
    have = {str(a) for a in san.get_values_for_type(x509.IPAddress)}
    left = cert.not_valid_after_utc - datetime.datetime.now(datetime.timezone.utc)
    return all(h in have for h in hosts) and left.days > 30


def ensure(folder: Path, host: str) -> dict:
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    folder.mkdir(parents=True, exist_ok=True)
    cert_p, key_p = folder / "team-cert.pem", folder / "team-key.pem"
    hosts = {host, "127.0.0.1"}
    if host in ("0.0.0.0", "::"):
        try:
            hosts |= {a[4][0] for a in socket.getaddrinfo(socket.gethostname(), None) if a[0] in (socket.AF_INET, socket.AF_INET6)}
        except OSError:
            pass
    hosts = sorted(h.split("%")[0] for h in hosts - {"0.0.0.0", "::"})
    if cert_p.exists() and key_p.exists():
        pem = cert_p.read_text()
        if _covers(pem, hosts):
            return {"cert": str(cert_p), "key": str(key_p), "pem": pem, "fingerprint": fingerprint(pem)}
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "formCAD team server")])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now - datetime.timedelta(days=400)).not_valid_after(now + datetime.timedelta(days=3650))
            .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address(h)) for h in hosts]), critical=False)
            .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
            .sign(key, hashes.SHA256()))
    pem = cert.public_bytes(serialization.Encoding.PEM).decode()
    fd = os.open(str(key_p), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    cert_p.write_text(pem)
    return {"cert": str(cert_p), "key": str(key_p), "pem": pem, "fingerprint": fingerprint(pem)}


def fetch(host: str, port: int, timeout: float = 6.0) -> str:
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    with socket.create_connection((host, port), timeout=timeout) as sock:
        with ctx.wrap_socket(sock) as tls:
            der = tls.getpeercert(binary_form=True)
    return ssl.DER_cert_to_PEM_cert(der)


def context(pem: str) -> ssl.SSLContext:
    """Trusts this one certificate and no other. Its dates and address are left out: the fingerprint was compared, the clocks of two computers differ and an address changes."""
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.load_verify_locations(cadata=pem)
    ctx.check_hostname = False
    ctx.verify_flags = ssl.VerifyFlags((ctx.verify_flags & ~getattr(ssl, "VERIFY_X509_STRICT", 0)) | NO_CHECK_TIME)
    return ctx
