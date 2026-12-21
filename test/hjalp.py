"""Det testerna delar: certifikat, en klocka som talar protokollet och en ledig port."""
import datetime
import os
import random
import socket
import ssl
import struct
import sys
import tempfile
import time
from pathlib import Path

os.environ["KLOCKMICK_MAPP"] = tempfile.mkdtemp(prefix="klockmick-test-")
sys.path.insert(0, str(Path(__file__).resolve().parent))

from cryptography import x509  # noqa: E402
from cryptography.hazmat.primitives import hashes, serialization  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import ec  # noqa: E402
from cryptography.x509.oid import NameOID  # noqa: E402

import simulering  # noqa: E402,F401  (lägger till mappen pc i sökvägen)

import identitet  # noqa: E402
import server as srv  # noqa: E402

ROT = Path(__file__).resolve().parent.parent
RUTA = b"\x11\x22" * 320
CTRL, WIN = 0xA2, 0x5B


def nytt_cert(mapp, namn, utfardare=None):
    """(certfil, nyckelfil, der, nyckel, cert). Självsignerat, eller utfärdat av ett annat certifikat."""
    nyckel = ec.generate_private_key(ec.SECP256R1())
    n = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, namn)])
    cert = (x509.CertificateBuilder().subject_name(n).issuer_name(utfardare[4].subject if utfardare else n)
            .public_key(nyckel.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(datetime.datetime(2020, 1, 1)).not_valid_after(datetime.datetime(2049, 1, 1))
            .sign(utfardare[3] if utfardare else nyckel, hashes.SHA256()))
    c, k = mapp / (namn + ".crt"), mapp / (namn + ".key")
    c.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    k.write_bytes(nyckel.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                       serialization.NoEncryption()))
    return c, k, cert.public_bytes(serialization.Encoding.DER), nyckel, cert


class Klocka:
    """Samma beteende som Lank.java: kontrollerar datorns certifikat byte för byte."""

    def __init__(self, port, cert=None, version=None):
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        ctx.check_hostname, ctx.verify_mode = False, ssl.CERT_NONE
        if version:
            ctx.maximum_version = version
        if cert:
            ctx.load_cert_chain(cert[0], cert[1])
        self.s = ctx.wrap_socket(socket.create_connection(("127.0.0.1", port), timeout=5))
        if self.s.getpeercert(True) != identitet.dator_der():
            self.s.close()
            raise ssl.SSLError("inte den parkopplade datorn")

    def skicka(self, typ, data=b""):
        self.s.sendall(struct.pack(">BH", typ, len(data)) + data)

    def las(self, tid=5):
        self.s.settimeout(tid)
        typ, n = struct.unpack(">BH", self._exakt(3))
        return typ, self._exakt(n)

    def _exakt(self, n):
        ut = b""
        while len(ut) < n:
            d = self.s.recv(n - len(ut))
            if not d:
                raise ConnectionError("stängd")
            ut += d
        return ut

    def prata(self, rutor, paus=0.0, lage=b""):
        self.skicka(srv.START, lage)
        for _ in range(rutor):
            self.skicka(srv.LJUD, RUTA)
            time.sleep(paus)

    def nasta(self, sokt, tid=8):
        """Innehållet i nästa meddelande av en viss typ. Andra meddelanden hoppas över."""
        while True:
            typ, data = self.las(tid)
            if typ == sokt:
                return data

    def resultat(self, tid=8):
        return self.nasta(srv.RESULTAT, tid)[0]

    def text(self, slag, tid=8):
        """(nummer, text) i nästa HK-47-text av ett visst slag."""
        while True:
            data = self.nasta(srv.HK_TEXT, tid)
            if data[0] == slag:
                return int.from_bytes(data[1:3], "big"), data[3:].decode()


def ledig_port():
    """En TCP-port vars grannport också går att öppna för UDP. Windows reserverar egna portintervall."""
    for port in random.sample(range(47820, 47950, 2), 65):   # slumpad ordning, så att två testkörningar inte krockar
        with socket.socket() as tcp, socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as udp:
            try:
                for s, p in ((tcp, port), (udp, port + 1)):
                    s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
                    s.bind(("127.0.0.1", p))
            except OSError:
                continue
            return port
    raise RuntimeError("ingen ledig port mellan 47820 och 47950")


def vanta(villkor, tid=6.0):
    slut = time.monotonic() + tid
    while not villkor() and time.monotonic() < slut:
        time.sleep(0.02)
    return villkor()


def ansluten(port, cert):
    k = Klocka(port, cert)
    assert k.las() == (srv.VALKOMMEN, b"")
    return k


def ny_klocka(port, cert):
    """En klocka med version 1.1 som har sagt hej och fått datorns läge."""
    k = ansluten(port, cert)
    k.skicka(srv.HEJ, (2).to_bytes(4, "big"))
    return k, k.nasta(srv.LAGE)


def nekas(port, cert=None, version=None):
    """Sant om servern stänger utan att någonsin säga välkommen."""
    try:
        Klocka(port, cert, version).las()
    except (ssl.SSLError, ConnectionError, OSError):
        return True
    return False


