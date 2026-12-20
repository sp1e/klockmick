"""Datorns identitet, den parkopplade klockan och godkända nät. Allt ligger i ~/.klockmick."""
import base64
import datetime
import hashlib
import json
import os
import secrets
import ssl
from pathlib import Path

import win

MAPP = Path(os.environ.get("KLOCKMICK_MAPP") or Path.home() / ".klockmick")
CERT, NYCKEL, HEMLIGT = MAPP / "dator.crt", MAPP / "dator.key", MAPP / "hemligt.bin"
KLOCKA, NAT = MAPP / "klocka.der", MAPP / "nat.json"
PORT = 47810


class EjParkopplad(Exception):
    """Ingen klocka är parkopplad ännu."""


def _skriv(fil, data):
    """Skriver hela filen eller ingenting."""
    MAPP.mkdir(parents=True, exist_ok=True)
    tmp = fil.with_name(fil.name + ".ny")
    tmp.write_bytes(data)
    os.replace(tmp, fil)


def _hemligheter():
    return json.loads(win.las_upp(HEMLIGT.read_bytes()))


def skapa():
    """Ny nyckel och nytt certifikat för datorn. En tidigare parkopplad klocka slutar gälla."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    KLOCKA.unlink(missing_ok=True)
    losen, sok = secrets.token_hex(32), secrets.token_hex(32)
    nyckel = ec.generate_private_key(ec.SECP256R1())
    namn = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Klockmick dator")])
    cert = (x509.CertificateBuilder().subject_name(namn).issuer_name(namn).public_key(nyckel.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(datetime.datetime(2020, 1, 1)).not_valid_after(datetime.datetime(2049, 12, 31))
            .sign(nyckel, hashes.SHA256()))
    _skriv(HEMLIGT, win.skydda(json.dumps({"losen": losen, "sok": sok}).encode()))
    _skriv(NYCKEL, nyckel.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                        serialization.BestAvailableEncryption(losen.encode())))
    _skriv(CERT, cert.public_bytes(serialization.Encoding.PEM))


def dator_der():
    return ssl.PEM_cert_to_DER_cert(CERT.read_text("ascii"))


def soknyckel():
    """Nyckeln som signerar klockans sökning efter datorn på nätet."""
    return bytes.fromhex(_hemligheter()["sok"])


def parkod(klocka):
    """16 siffror över båda certifikaten och söknyckeln. Klockan räknar ut samma kod, se Nycklar.java."""
    h = hashlib.sha256(b"klockmick-kod\x01" + hashlib.sha256(dator_der()).digest()
                       + hashlib.sha256(klocka).digest() + soknyckel()).digest()
    return "%016d" % (int.from_bytes(h[:8], "big") % 10 ** 16)


def stampel():
    """Ändras när parkopplingen görs om eller tas bort."""
    try:
        return hashlib.sha256(KLOCKA.read_bytes() + CERT.read_bytes()).digest()
    except FileNotFoundError:
        return None


def spara_klocka(der):
    """Sparar klockans certifikat efter kontroll att det är en P-256-nyckel som klockan själv har signerat."""
    from cryptography import x509
    from cryptography.hazmat.primitives.asymmetric import ec
    cert = x509.load_der_x509_certificate(der)
    nyckel = cert.public_key()
    if not isinstance(nyckel, ec.EllipticCurvePublicKey) or nyckel.curve.name != "secp256r1":
        raise ValueError("klockans nyckel har fel typ")
    cert.verify_directly_issued_by(cert)
    _skriv(KLOCKA, der)


def klocka_der():
    try:
        return KLOCKA.read_bytes()
    except FileNotFoundError:
        raise EjParkopplad("Ingen klocka är parkopplad. Kör: python klockmick.py installera") from None


def fingeravtryck(der):
    return " ".join(hashlib.sha256(der).hexdigest()[i:i + 4] for i in range(0, 16, 4))


def tls_server():
    """TLS 1.3 där bara den parkopplade klockans certifikat godtas."""
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_3
    ctx.num_tickets = 0  # ingen återupptagen session: varje anslutning bevisar nyckeln på nytt
    ctx.load_cert_chain(CERT, NYCKEL, password=lambda: _hemligheter()["losen"])
    ctx.load_verify_locations(cadata=klocka_der())
    ctx.verify_flags |= ssl.VERIFY_X509_PARTIAL_CHAIN
    ctx.verify_mode = ssl.CERT_REQUIRED
    return ctx


def godkanda_nat():
    try:
        return [str(n) for n in json.loads(NAT.read_text("utf-8"))]
    except FileNotFoundError:
        return []


def godkann_nat(avtryck):
    _skriv(NAT, json.dumps(sorted(set(godkanda_nat()) | {avtryck}), indent=1).encode())


def glom_parkoppling():
    for fil in (KLOCKA, NYCKEL, CERT, HEMLIGT):
        fil.unlink(missing_ok=True)


def glom():
    """Tar bort nycklar, parkoppling och godkända nät."""
    glom_parkoppling()
    NAT.unlink(missing_ok=True)


def b64(data):
    return base64.b64encode(data).decode("ascii")
