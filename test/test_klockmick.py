"""Prov av datordelen över riktig TLS på 127.0.0.1, med simulerade tangenter och simulerat ljud.

    python -m pytest test
"""
import datetime
import hashlib
import hmac
import os
import random
import re
import socket
import ssl
import struct
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import pytest

os.environ["KLOCKMICK_MAPP"] = tempfile.mkdtemp(prefix="klockmick-test-")
sys.path.insert(0, str(Path(__file__).resolve().parent))

from cryptography import x509  # noqa: E402
from cryptography.hazmat.primitives import hashes, serialization  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import ec  # noqa: E402
from cryptography.x509.oid import NameOID  # noqa: E402

from simulering import LOKALT, LatsasDator  # noqa: E402

import diktering  # noqa: E402
import identitet  # noqa: E402
import installera  # noqa: E402
import klockmick  # noqa: E402
import natverk  # noqa: E402
import server as srv  # noqa: E402
import win  # noqa: E402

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
        h = b""
        while len(h) < 3:
            d = self.s.recv(3 - len(h))
            if not d:
                raise ConnectionError("stängd")
            h += d
        typ, n = struct.unpack(">BH", h)
        return typ, self.s.recv(n) if n else b""

    def prata(self, rutor, paus=0.0):
        self.skicka(srv.START)
        for _ in range(rutor):
            self.skicka(srv.LJUD, RUTA)
            time.sleep(paus)

    def resultat(self, tid=8):
        while True:
            typ, data = self.las(tid)
            if typ == srv.RESULTAT:
                return data[0]


@pytest.fixture(scope="session")
def mapp():
    return Path(os.environ["KLOCKMICK_MAPP"])


@pytest.fixture(scope="session")
def klockcert(mapp):
    identitet.skapa()
    cert = nytt_cert(mapp, "klocka")
    identitet.spara_klocka(cert[2])
    return cert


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


@pytest.fixture
def miljo(klockcert):
    """(dator, server, port, loggrader)"""
    dator, logg = LatsasDator(), []
    port = ledig_port()
    sv = srv.Server(identitet.tls_server(), identitet.klocka_der(), identitet.soknyckel(),
                    diktering.Dikterare(dator, logg.append), logg.append, port)
    sv.oppna(LOKALT)
    yield dator, sv, port, logg
    sv.stang()
    vanta(lambda: not dator.tangenter.nere)
    assert not dator.tangenter.nere, "en tangent fastnade"


def vanta(villkor, tid=6.0):
    slut = time.monotonic() + tid
    while not villkor() and time.monotonic() < slut:
        time.sleep(0.02)
    return villkor()


def ansluten(port, cert):
    k = Klocka(port, cert)
    assert k.las() == (srv.VALKOMMEN, b"")
    return k


def nekas(port, cert=None, version=None):
    """Sant om servern stänger utan att någonsin säga välkommen."""
    try:
        Klocka(port, cert, version).las()
    except (ssl.SSLError, ConnectionError, OSError):
        return True
    return False


# ------------------------------------------------------------ en vanlig diktering

def test_hel_diktering(miljo, klockcert):
    dator, _, port, _ = miljo
    k = ansluten(port, klockcert)
    k.prata(25, 0.02)
    k.skicka(srv.STOPP)
    assert k.resultat() == diktering.KLAR
    assert bytes(dator.spelat) == RUTA * 25
    assert dator.handelser == ["ljud öppet", ("ner", CTRL), ("ner", WIN), ("upp", CTRL), ("upp", WIN), "ljud stängt"]


def test_tva_i_rad_och_ping(miljo, klockcert):
    dator, _, port, _ = miljo
    k = ansluten(port, klockcert)
    k.skicka(srv.PING)
    assert k.las()[0] == srv.PONG
    for _ in range(2):
        k.prata(5)
        k.skicka(srv.STOPP)
        assert k.resultat() == diktering.KLAR
    assert bytes(dator.spelat) == RUTA * 10


# ------------------------------------------------------------ fel motpart

def test_utan_certifikat_nekas(miljo):
    dator, _, port, _ = miljo
    assert nekas(port)
    assert not dator.handelser


def test_fel_certifikat_nekas(miljo, mapp):
    assert nekas(miljo[2], nytt_cert(mapp, "framling"))


def test_certifikat_utfardat_av_klockan_nekas(miljo, mapp, klockcert):
    """Klockans eget certifikat är tillitspunkt, men ett barn till det ska ändå inte släppas in."""
    assert nekas(miljo[2], nytt_cert(mapp, "barn", klockcert))


def test_samma_namn_annan_nyckel_nekas(miljo, tmp_path):
    assert nekas(miljo[2], nytt_cert(tmp_path, "klocka"))


def test_aldre_tls_nekas(miljo, klockcert):
    assert nekas(miljo[2], klockcert, ssl.TLSVersion.TLSv1_2)


def test_falsk_dator_avslojas(mapp, klockcert):
    """En annan dator på nätet får inget från klockan, för certifikatet kontrolleras före första byten."""
    falsk = nytt_cert(mapp, "falsk")
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(falsk[0], falsk[1])
    with socket.create_server(("127.0.0.1", 0)) as lyssnare:
        def ta_emot():
            s, _ = lyssnare.accept()
            try:
                ctx.wrap_socket(s, server_side=True).close()
            except OSError:
                s.close()
        threading.Thread(target=ta_emot, daemon=True).start()
        with pytest.raises(ssl.SSLError, match="parkopplade"):
            Klocka(lyssnare.getsockname()[1], klockcert)


def test_vidarebefordrad_anslutning_ger_inget(miljo, klockcert):
    """En angripare mitt emellan ser bara krypterad trafik, och en ändrad byte bryter anslutningen."""
    dator, _, port, _ = miljo
    sett, andra = bytearray(), threading.Event()
    with socket.create_server(("127.0.0.1", 0)) as lyssnare:
        def pumpa(fran, till, spara):
            try:
                while data := fran.recv(65536):
                    if spara:
                        sett.extend(data)
                        if andra.is_set():
                            data = data[:-1] + bytes([data[-1] ^ 1])
                    till.sendall(data)
            except OSError:
                pass
            for s in (fran, till):
                s.close()

        def mellanhand():
            a, _ = lyssnare.accept()
            b = socket.create_connection(("127.0.0.1", port))
            threading.Thread(target=pumpa, args=(a, b, True), daemon=True).start()
            threading.Thread(target=pumpa, args=(b, a, False), daemon=True).start()
        threading.Thread(target=mellanhand, daemon=True).start()
        k = ansluten(lyssnare.getsockname()[1], klockcert)
        k.prata(5, 0.02)
        assert vanta(lambda: bytes(dator.spelat) == RUTA * 5)
        assert RUTA[:16] not in sett
        andra.set()
        k.skicka(srv.LJUD, RUTA)
        with pytest.raises((OSError, ConnectionError)):
            while True:
                k.las(4)
    assert bytes(dator.spelat) == RUTA * 5
    assert vanta(lambda: not dator.tangenter.nere)


# ------------------------------------------------------------ belastning och trasiga meddelanden

def fran(adress, port):
    s = socket.socket()
    s.bind((adress, 0))
    s.connect(("127.0.0.1", port))
    return s


def test_en_enhet_kan_inte_ta_alla_platser(miljo, klockcert):
    _, _, port, _ = miljo
    angrepp = [fran("127.0.0.9", port) for _ in range(40)]
    ansluten(port, klockcert)
    for s in angrepp:
        s.close()


def test_langsam_handskakning_bryts(miljo, klockcert):
    _, _, port, _ = miljo
    tysta = [fran("127.0.0.%d" % (9 + i // 2), port) for i in range(srv.MAX_OPROVADE)]
    t0 = time.monotonic()

    def droppa():
        hej = b"\x16\x03\x01\x02\x00\x01\x00\x01\xfc\x03\x03" + bytes(60)   # en äkta början på en handskakning
        for i in range(len(hej)):
            for s in tysta:
                try:
                    s.sendall(hej[i:i + 1])
                except OSError:
                    pass
            time.sleep(0.2)
    threading.Thread(target=droppa, daemon=True).start()
    tysta[0].settimeout(10)
    try:
        assert tysta[0].recv(100) is not None
    except OSError:
        pass
    assert srv.HANDSKAKNING_SEK - 1 < time.monotonic() - t0 < srv.HANDSKAKNING_SEK + 1.5
    time.sleep(0.3)
    ansluten(port, klockcert)   # platserna är lediga igen
    for s in tysta:
        s.close()


@pytest.mark.parametrize("ram", [
    struct.pack(">BH", srv.LJUD, 10) + b"x" * 10, struct.pack(">BH", srv.LJUD, 65535),
    struct.pack(">BH", srv.START, 1) + b"x", struct.pack(">BH", 0x77, 0), struct.pack(">BH", srv.RESULTAT, 0)])
def test_trasiga_ramar_stanger(miljo, klockcert, ram):
    dator, _, port, _ = miljo
    k = ansluten(port, klockcert)
    k.s.sendall(ram)
    with pytest.raises((OSError, ConnectionError)):
        k.las(3)
    assert not dator.handelser


def test_for_snabbt_ljud_bryts(miljo, klockcert):
    dator, _, port, _ = miljo
    k = ansluten(port, klockcert)
    k.skicka(srv.START)
    with pytest.raises((OSError, ConnectionError)):
        for _ in range(3000):
            k.skicka(srv.LJUD, RUTA)
        while True:
            k.las(3)
    assert vanta(lambda: "ljud stängt" in dator.handelser)


def test_ljud_utan_start_slangs(miljo, klockcert):
    dator, _, port, _ = miljo
    k = ansluten(port, klockcert)
    for _ in range(10):
        k.skicka(srv.LJUD, RUTA)
    k.skicka(srv.STOPP)
    k.skicka(srv.PING)
    assert k.las()[0] == srv.PONG
    assert not dator.handelser and not dator.spelat


# ------------------------------------------------------------ tangenterna släpps alltid

def test_tappad_kontakt(miljo, klockcert):
    dator, _, port, _ = miljo
    k = ansluten(port, klockcert)
    k.prata(5, 0.02)
    assert vanta(lambda: dator.tangenter.nere)
    k.s.close()
    assert vanta(lambda: "ljud stängt" in dator.handelser)
    assert not dator.tangenter.nere


def test_klockan_tystnar(miljo, klockcert):
    dator, _, port, _ = miljo
    k = ansluten(port, klockcert)
    k.prata(5, 0.02)
    assert k.resultat() == diktering.TAPPAD
    assert not dator.tangenter.nere


def test_skarmen_lases_under_diktering(miljo, klockcert):
    dator, _, port, _ = miljo
    k = ansluten(port, klockcert)
    k.prata(10, 0.02)
    assert vanta(lambda: dator.tangenter.nere)
    dator.last = True
    assert k.resultat() == diktering.LAST
    assert dator.tangenter.nere          # Windows tar inte emot släppet förrän skärmen är upplåst
    k.skicka(srv.STOPP)
    dator.last = False
    assert vanta(lambda: not dator.tangenter.nere, 2)
    time.sleep(0.3)
    k.prata(3)
    k.skicka(srv.STOPP)
    assert k.resultat() == diktering.KLAR


@pytest.mark.parametrize("kod", [diktering.INGEN_KABEL, diktering.INGEN_WISPR, diktering.UPPTAGEN])
def test_hinder_ger_besked_utan_tangenter(miljo, klockcert, kod):
    dator, _, port, _ = miljo
    dator.stopp = kod
    k = ansluten(port, klockcert)
    k.prata(3)
    k.skicka(srv.STOPP)
    assert k.resultat() == kod
    assert not dator.handelser


def test_ljudfel_ger_besked(miljo, klockcert):
    dator, _, port, _ = miljo
    dator.ljudfel = True
    k = ansluten(port, klockcert)
    k.prata(3)
    assert k.resultat() == diktering.FEL
    dator.ljudfel = False
    k.skicka(srv.STOPP)
    k.prata(3)
    k.skicka(srv.STOPP)
    assert k.resultat() == diktering.KLAR   # låset släpptes efter felet


def test_tidsgrans(miljo, klockcert, monkeypatch):
    monkeypatch.setattr(diktering, "MAX_SEKUNDER", 1)
    dator, _, port, _ = miljo
    k = ansluten(port, klockcert)
    k.prata(60, 0.01)
    assert k.resultat() == diktering.TIDSGRANS
    assert len(dator.spelat) <= win.BYTE_PER_SEK


def test_ny_anslutning_ersatter_den_gamla(miljo, klockcert):
    dator, _, port, _ = miljo
    k1 = ansluten(port, klockcert)
    k1.prata(5, 0.02)
    k2 = ansluten(port, klockcert)
    assert vanta(lambda: "ljud stängt" in dator.handelser)
    k2.prata(5)
    k2.skicka(srv.STOPP)
    assert k2.resultat() == diktering.KLAR


def test_natet_forsvinner(miljo, klockcert):
    dator, sv, port, _ = miljo
    k = ansluten(port, klockcert)
    k.prata(5, 0.02)
    assert vanta(lambda: dator.tangenter.nere)
    sv.stang()
    assert vanta(lambda: "ljud stängt" in dator.handelser)
    with pytest.raises(OSError):
        socket.create_connection(("127.0.0.1", port), timeout=1)


def test_misslyckat_slapp_provas_igen():
    forsok = []

    def skicka(vk, upp):
        forsok.append((vk, upp))
        if upp and len(forsok) < 5:
            raise win.WinFel("upptaget")
    t = win.Kortkommando([CTRL, WIN], skicka)
    t.tryck()
    t.slapp()
    assert not t.nere and forsok[-1] == (WIN, True)


# ------------------------------------------------------------ nätlås och sökning

def test_fel_subnat_nekas(klockcert):
    logg = []
    sv = srv.Server(identitet.tls_server(), identitet.klocka_der(), identitet.soknyckel(),
                    diktering.Dikterare(LatsasDator(), logg.append), logg.append, 47950)
    sv.oppna(natverk.Nat("127.0.0.1", 30, "test"))   # 127.0.0.0/30
    try:
        s = socket.socket()
        s.bind(("127.0.0.9", 0))
        s.settimeout(3)
        s.connect(("127.0.0.1", 47950))
        try:
            assert s.recv(10) == b""
        except ConnectionError:
            pass
    finally:
        sv.stang()


def fraga(nyckel, tal):
    f = natverk.FRAGA + tal
    return f + hmac.new(nyckel, f, hashlib.sha256).digest()


def test_sokning(miljo):
    _, _, port, _ = miljo
    nyckel, tal = identitet.soknyckel(), os.urandom(16)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as u:
        u.settimeout(0.5)
        for falsk in (fraga(b"x" * 32, tal), b"KMIC?\x01", b"", fraga(nyckel, tal)[:-1], b"x" * 400):
            u.sendto(falsk, ("127.0.0.1", port + 1))
            with pytest.raises(TimeoutError):
                u.recvfrom(100)
        u.sendto(fraga(nyckel, tal), ("127.0.0.1", port + 1))
        svar = u.recvfrom(100)[0]
        for _ in range(200):   # en inspelad fråga slutar besvaras och tränger inte undan en ny
            u.sendto(fraga(nyckel, tal), ("127.0.0.1", port + 1))
        nytt = os.urandom(16)
        u.sendto(fraga(nyckel, nytt), ("127.0.0.1", port + 1))
        svaren = []
        with pytest.raises(TimeoutError):
            while True:
                svaren.append(u.recvfrom(100)[0])
    assert len(svaren) == srv.SVAR_PER_FRAGA
    assert svaren[-1][8:] == hmac.new(nyckel, natverk.SVAR + nytt + svaren[-1][6:8], hashlib.sha256).digest()
    assert svar[:8] == natverk.SVAR + struct.pack(">H", port)
    assert svar[8:] == hmac.new(nyckel, natverk.SVAR + tal + svar[6:8], hashlib.sha256).digest()


# ------------------------------------------------------------ parkoppling

@pytest.fixture
def egen_mapp(tmp_path, monkeypatch):
    """En egen identitet, så att testet kan byta parkoppling utan att störa de andra."""
    for namn in ("CERT", "NYCKEL", "HEMLIGT", "KLOCKA", "NAT"):
        monkeypatch.setattr(identitet, namn, tmp_path / getattr(identitet, namn).name)
    monkeypatch.setattr(identitet, "MAPP", tmp_path)
    identitet.skapa()
    return tmp_path


def svara(monkeypatch, *svar):
    rader = iter(svar)
    monkeypatch.setattr("builtins.input", lambda _="": next(rader))


def test_klockan_godkanns_forst_med_ratt_kod(egen_mapp, monkeypatch):
    der = nytt_cert(egen_mapp, "ny")[2]
    kod = identitet.parkod(der)
    svara(monkeypatch, "1234", "%s %s" % (kod[:8], kod[8:]))
    installera.bekrafta(der)
    assert identitet.klocka_der() == der


def test_falsk_klocka_under_installationen(egen_mapp, monkeypatch):
    """Den äkta klockan visar en annan kod än den som hör till det mottagna certifikatet."""
    akta, falsk = nytt_cert(egen_mapp, "akta")[2], nytt_cert(egen_mapp, "falsk")[2]
    svara(monkeypatch, *[identitet.parkod(akta)] * 3)
    with pytest.raises(installera.InstallationsFel):
        installera.bekrafta(falsk)
    assert identitet.stampel() is None and not identitet.HEMLIGT.exists()


def test_ny_parkoppling_medan_mottagaren_kor(egen_mapp, monkeypatch):
    gammal, ny = nytt_cert(egen_mapp, "gammal"), nytt_cert(egen_mapp, "ny")
    identitet.spara_klocka(gammal[2])
    monkeypatch.setattr(identitet, "PORT", 47960)
    monkeypatch.setattr(klockmick, "valj_nat", lambda: LOKALT)
    monkeypatch.setattr(klockmick.time, "sleep", lambda s, riktig=time.sleep: riktig(min(s, 0.05)))
    dikterare = diktering.Dikterare(LatsasDator(), lambda t: None)

    def mottagare():
        for _ in range(2):
            klockmick.ta_emot(dikterare)
            while identitet.stampel() is None:
                time.sleep(0.02)
    threading.Thread(target=mottagare, daemon=True).start()
    assert vanta(lambda: not nekas(47960, gammal))
    identitet.skapa()
    identitet.spara_klocka(ny[2])
    assert vanta(lambda: not nekas(47960, ny))
    assert nekas(47960, gammal)
    identitet.glom()
    assert vanta(lambda: nekas(47960, ny))


# ------------------------------------------------------------ hemligheter på disk

def test_hemligheter_ligger_krypterade(mapp, klockcert):
    ihop = (mapp / "dator.key").read_bytes() + (mapp / "hemligt.bin").read_bytes()
    assert b"ENCRYPTED PRIVATE KEY" in ihop
    assert identitet.soknyckel() not in ihop and identitet.soknyckel().hex().encode() not in ihop


def test_ny_identitet_glommer_klockan(tmp_path, monkeypatch, klockcert):
    for namn in ("MAPP", "CERT", "NYCKEL", "HEMLIGT", "KLOCKA", "NAT"):
        gammal = getattr(identitet, namn)
        monkeypatch.setattr(identitet, namn, tmp_path if namn == "MAPP" else tmp_path / gammal.name)
    identitet.skapa()
    identitet.spara_klocka(klockcert[2])
    identitet.skapa()
    with pytest.raises(identitet.EjParkopplad):
        identitet.klocka_der()


def test_klockans_certifikat_kontrolleras():
    with pytest.raises(ValueError):
        identitet.spara_klocka(b"inget certifikat")


@pytest.mark.parametrize("koder", [[], [0x41], [CTRL, 0x41], [0x20], [CTRL, 0x0D]])
def test_farliga_kortkommandon_nekas(koder):
    with pytest.raises(ValueError):
        win.Kortkommando(koder, lambda vk, upp: None)


def _kor_anslut(monkeypatch, svar, adb, lagen=()):
    svar, anrop, lagen = iter(svar), [], iter(lagen)

    def latsas(_, *arg, **__):
        anrop.append(arg)
        return adb(arg)
    monkeypatch.setattr(installera, "_adb", latsas)
    monkeypatch.setattr(installera, "_sok", lambda _: next(lagen, "ok"))
    monkeypatch.setattr("builtins.input", lambda _="": next(svar))
    return installera.anslut("adb", natverk.Nat("10.0.0.2", 24, "prov")), anrop


def test_anslut_utan_ny_parkoppling(monkeypatch):
    serie, anrop = _kor_anslut(monkeypatch, ["10.0.0.5:4000"], lambda a: (0, "connected to 10.0.0.5:4000"))
    assert serie == "10.0.0.5:4000" and [a[0] for a in anrop] == ["connect"]


def test_anslut_klarar_fel_kod_och_ny_port(monkeypatch, mapp):
    parad = []

    def adb(arg):
        if arg[0] == "pair":
            if arg[2] != "222222":
                return 1, "Failed: Wrong password or connection was dropped."
            parad.append(1)
            return 0, "Successfully paired to 10.0.0.5:5002"
        if parad and arg[1] == "10.0.0.5:4001":
            return 0, "connected to 10.0.0.5:4001"
        return 0, "failed to connect to %s" % arg[1]
    serie, _ = _kor_anslut(monkeypatch, ["10.0.0.5:4000", "10.0.0.5:5001", "111111", "10.0.0.5:5002", "222222",
                                         "10.0.0.5:4001"], adb)
    assert serie == "10.0.0.5:4001"
    logg = (mapp / "installation.log").read_text(encoding="utf-8")
    assert "Wrong password" in logg and "111111" not in logg and "222222" not in logg


def test_anslut_ger_upp(monkeypatch):
    with pytest.raises(installera.InstallationsFel):
        _kor_anslut(monkeypatch, ["10.0.0.5:4000"] + ["10.0.0.5:5001", "111111"] * 3,
                    lambda a: (1, "Failed"))


def test_ingen_kod_fragas_innan_klockan_svarar(monkeypatch, capsys):
    """Når datorn inte klockan ska installationen säga det, och vänta med att be om en kod."""
    monkeypatch.setattr(natverk, "wifinamn", lambda: "Hemma 5")
    serie, anrop = _kor_anslut(monkeypatch, ["10.0.0.5:4000", "10.0.0.5:4001", "10.0.0.5:4002"],
                               lambda a: (0, "connected to %s" % a[1]), ["tyst", "port", "ok"])
    assert serie == "10.0.0.5:4002" and [a[0] for a in anrop] == ["connect"]
    ut = capsys.readouterr().out
    assert "Hemma 5" in ut and "inte på den porten" in ut and "Parkoppla ny enhet" not in ut


def test_klockan_nas_aldrig(monkeypatch, capsys):
    monkeypatch.setattr(natverk, "wifinamn", lambda: None)
    with pytest.raises(installera.InstallationsFel, match="ingen kontakt"):
        _kor_anslut(monkeypatch, ["10.9.0.5:4000"] * 5, lambda a: pytest.fail("adb kördes"), ["tyst"] * 5)
    assert "ett annat nät än datorn" in capsys.readouterr().out


def test_onadd_klocka_skyller_inte_pa_koden(monkeypatch, capsys):
    with pytest.raises(installera.InstallationsFel):
        _kor_anslut(monkeypatch, ["10.0.0.5:4000"] + ["10.0.0.5:5001", "111111"] * 3,
                    lambda a: (1, "error: protocol fault (couldn't read status message): No error"))
    ut = capsys.readouterr().out
    assert "koden är inte prövad" in ut and "godtog inte koden" not in ut


def test_sok_skiljer_pa_lagena(monkeypatch):
    monkeypatch.setattr(installera, "SOKTID", 0.2)
    with socket.create_server(("127.0.0.1", 0)) as s:
        oppen = "127.0.0.1:%d" % s.getsockname()[1]
        assert installera._sok(oppen) == "ok"

    def tyst(*_, **__):
        raise TimeoutError
    monkeypatch.setattr(installera.socket, "create_connection", tyst)
    for svar, lage in ((True, "port"), (False, "tyst")):
        monkeypatch.setattr(natverk, "svarar", lambda _, s=svar: s)
        assert installera._sok("10.0.0.5:4000") == lage


@pytest.mark.parametrize("adress, ok", [
    ("192.168.1.50:39509", True), ("192.168.1.50.39509", False), ("192.168.1.50", False),
    ("192.168.1.50:99999", False), ("192.168.1.999:4000", False), ("192.168.1.50:0", False), ("", False)])
def test_adresser(adress, ok):
    assert installera._ar_adress(adress) is ok


def _som_cmd(fil, kod, mapp):
    """Kör kod med samma Python-flaggor som startfilen. Testerna själva körs utan dem och missar annars paket."""
    rad = next(r for r in (ROT / fil).read_text("utf-8").splitlines() if r.startswith("python "))
    flaggor = re.match(r"python ((?:-\w+ )*)", rad)[1].split()
    start = "import sys; sys.path.insert(0, %r); " % str(ROT / "pc")
    return subprocess.run([sys.executable, *flaggor, "-B", "-c", start + kod], capture_output=True, text=True,
                          timeout=60, cwd=mapp, env={**os.environ, "KLOCKMICK_MAPP": str(mapp)})


def test_startfilerna_hittar_alla_paket(tmp_path):
    r = _som_cmd("Installera på klockan.cmd", "import installera, identitet; installera.kontrollera_paket(); "
                 "identitet.skapa(); print(len(identitet.dator_der()) > 200)", tmp_path)
    assert r.stdout.strip() == "True", r.stderr
    # Mottagaren läser samma nycklar i sitt eget, mer isolerade läge.
    r = _som_cmd("Starta Klockmick.cmd", "import klockmick, identitet; print(len(identitet.soknyckel()))", tmp_path)
    assert r.stdout.strip() == "32", r.stderr


def test_installationen_kontrollerar_paketen_innan_klockan_rors(monkeypatch, tmp_path):
    monkeypatch.setattr(identitet, "MAPP", tmp_path)
    monkeypatch.setitem(sys.modules, "cryptography", None)
    monkeypatch.setattr(installera, "hitta_adb", lambda: pytest.fail("klockan rördes"))
    with pytest.raises(SystemExit) as fel:
        installera.kor()
    assert "pip install --user cryptography cffi" in str(fel.value)
    assert "avbrutet" in (tmp_path / "installation.log").read_text("utf-8")


def test_ovantat_fel_hamnar_i_loggen(monkeypatch, tmp_path):
    monkeypatch.setattr(identitet, "MAPP", tmp_path)
    monkeypatch.setattr(installera, "hitta_adb", lambda: 1 / 0)
    with pytest.raises(ZeroDivisionError):
        installera.kor()
    assert "oväntat fel: ZeroDivisionError" in (tmp_path / "installation.log").read_text("utf-8")
