"""Prov av datorns delar var för sig: mikrofonknappen, genomsläppet, HK-47-klienten, valen, autostart och menyn."""
import base64
import contextlib
import http.server
import json
import os
import socket
import struct
import threading
import time
import types
import wave
import zlib

import pytest

from hjalp import vanta
from simulering import LatsasDator, LatsasMikrofoner, latsasnav

import autostart  # noqa: I100
import genomslapp
import hk47
import ikon
import installningar
import klipp
import knappar
import mikrofon
import mottagare
import program
import server
import skarmbild
import win


# ---- mikrofonknappen

@pytest.fixture
def knapp(tmp_path, monkeypatch):
    monkeypatch.setattr(mikrofon, "SPAR", tmp_path / "mikrofon.json")
    return mikrofon.Knapp(LatsasMikrofoner(), lambda t: None)


def avstangda(knapp):
    return {i for i, (_, av, _) in knapp.ljud.enheter.items() if av}


def test_krasch_lamnar_inte_mikrofonen_avstangd(knapp):
    knapp.ljud.enheter["headset"][1] = True   # avstängd av någon annan: ska inte slås på av oss
    assert knapp.satt(False) == (True, False)
    ny = mikrofon.Knapp(knapp.ljud, lambda t: None)
    ny.aterstall()
    assert avstangda(ny) == {"headset"} and not mikrofon.SPAR.exists()


def test_avslut_mitt_i_avstangningen_gar_att_reparera(knapp, monkeypatch):
    def krasch(ident, av, riktig=knapp.ljud.satt):
        riktig(ident, av)
        raise KeyboardInterrupt("strömmen gick")
    with monkeypatch.context() as m, pytest.raises(KeyboardInterrupt):
        m.setattr(knapp.ljud, "satt", krasch)
        knapp.satt(False)
    assert avstangda(knapp)
    ny = mikrofon.Knapp(knapp.ljud, lambda t: None)
    ny.aterstall()
    assert not avstangda(ny)


def test_trasigt_sparat_lage(knapp):
    mikrofon.SPAR.write_text("{inte json")
    knapp.aterstall()
    assert not mikrofon.SPAR.exists() and not knapp.av


def test_headset_som_kopplas_in_tystas(knapp):
    knapp.satt(False)
    knapp.ljud.enheter["ny"] = ["Nytt headset", False, set()]
    knapp.vakta()
    assert avstangda(knapp) == {"inbyggd", "headset", "ny"}
    knapp.satt(True)
    assert not avstangda(knapp)


def test_pa_fran_datorn_galler_alla(knapp):
    knapp.satt(False)
    knapp.ljud.enheter["headset"][1] = False
    knapp.vakta()
    assert not avstangda(knapp) and not knapp.av


def test_motet_tar_slut(knapp, monkeypatch):
    knapp.satt(False)
    monkeypatch.setattr(mikrofon, "LEDIG_SEKUNDER", 0.05)
    time.sleep(0.1)
    knapp.vakta()
    assert knapp.av, "utan möte ligger avstängningen kvar"
    knapp.ljud.enheter["inbyggd"][2] = {4242}
    knapp.vakta()
    knapp.ljud.enheter["inbyggd"][2] = {os.getpid()}   # Klockmick själv räknas inte som ett möte
    knapp.vakta()
    time.sleep(0.1)
    knapp.vakta()
    assert not knapp.av and not avstangda(knapp)


@pytest.mark.parametrize("hur", ["klockan", "mötet", "avslut", "krasch"])
def test_urkopplat_headset_glomms_inte(knapp, monkeypatch, hur):
    """Windows minns avstängningen medan headsetet är borta, så det måste slås på när det kommer tillbaka."""
    enheter = knapp.ljud.enheter
    knapp.satt(False)
    if hur == "mötet":
        enheter["inbyggd"][2] = {4242}
        knapp.vakta()
        enheter["inbyggd"][2] = set()
    headset = enheter.pop("headset")
    if hur == "klockan":
        knapp.satt(True)
    elif hur == "mötet":
        monkeypatch.setattr(mikrofon, "LEDIG_SEKUNDER", 0)
        knapp.vakta()
        time.sleep(0.03)
        knapp.vakta()
    else:
        if hur == "avslut":
            knapp.aterstall()
        knapp = mikrofon.Knapp(knapp.ljud, lambda t: None)
        knapp.aterstall()
    assert not knapp.av and not avstangda(knapp) and headset[1]
    knapp.vakta()
    enheter["headset"] = headset
    knapp.vakta()
    assert not avstangda(knapp) and not mikrofon.SPAR.exists()


def test_urkopplat_headset_forblir_tyst_i_nasta_mote(knapp):
    enheter = knapp.ljud.enheter
    knapp.satt(False)
    headset = enheter.pop("headset")
    knapp.satt(True)
    knapp.satt(False)
    enheter["headset"] = headset
    knapp.vakta()
    assert knapp.av and avstangda(knapp) == {"inbyggd", "headset"}
    knapp.satt(True)
    assert not avstangda(knapp)


def test_tystnad_fast_allt_redan_var_avstangt(knapp):
    """Någon har stängt av mikrofonerna i Windows. Ett nytt headset ska ändå tystas när klockan har bett om det."""
    for e in knapp.ljud.enheter.values():
        e[1] = True
    assert knapp.satt(False) == (True, False) and knapp.av
    knapp.ljud.enheter["ny"] = ["Nytt headset", False, set()]
    knapp.vakta()
    assert "ny" in avstangda(knapp) and knapp.av
    knapp.ljud.enheter["inbyggd"][1] = False   # påslagen i Windows
    knapp.vakta()
    assert not knapp.av and "ny" not in avstangda(knapp)


def test_en_trasig_mikrofon_stoppar_inte_de_andra(knapp, monkeypatch):
    def satt(ident, av, riktig=knapp.ljud.satt):
        if ident == "inbyggd":
            raise OSError("enheten svarar inte")
        return riktig(ident, av)
    with monkeypatch.context() as m:
        m.setattr(knapp.ljud, "satt", satt)
        assert knapp.satt(False) == (True, True), "klockan ska visa att något fortfarande hörs"
        assert avstangda(knapp) == {"headset"}
        knapp.vakta()
        assert knapp.av
    knapp.vakta()
    assert avstangda(knapp) == {"inbyggd", "headset"}


def test_wispr_pa_fel_mikrofon(monkeypatch):
    monkeypatch.setattr(win, "wispr_processer", lambda: {7})
    m = mikrofon.Mikrofon
    kabel, inbyggd = "CABLE Output (VB-Audio Virtual Cable)", "Inbyggd"
    assert mikrofon.wispr_har_fel_mikrofon([m("a", inbyggd, False, {7}), m("b", kabel, False, frozenset())])
    assert not mikrofon.wispr_har_fel_mikrofon([m("a", inbyggd, False, {8}), m("b", kabel, False, {7})])
    assert not mikrofon.wispr_har_fel_mikrofon([m("a", inbyggd, False, {8})])


# ---- genomsläppet

class LatsasIn:
    def __init__(self):
        self.oppen = True

    def las(self):
        time.sleep(0.005)
        return bytes(genomslapp.RUTA)

    def stang(self):
        self.oppen = False


class LatsasUt:
    def __init__(self):
        self.antal, self.oppen = 0, True

    def spela(self, ruta):
        self.antal += 1

    def kvar(self):
        return 0.0

    def stang(self):
        self.oppen = False


class LatsasTangenter:
    def __init__(self):
        self.nere = self.lyssnar = False
        self.par, self.fel = [], None

    def nedtryckt(self):
        return self.nere

    def wispr_lyssnar(self):
        return self.lyssnar

    def oppna(self):
        if self.fel:
            raise self.fel
        self.par.append((LatsasIn(), LatsasUt()))
        return self.par[-1]


class LatsasDikterare:
    def __init__(self):
        self.pagar = False

    def upptagen(self):
        return self.pagar


@pytest.fixture
def slapp(monkeypatch):
    monkeypatch.setattr(genomslapp, "EFTER_SLAPP", 0.15)
    monkeypatch.setattr(genomslapp, "INGEN_START", 0.3)
    g = genomslapp.Genomslapp(LatsasTangenter(), LatsasDikterare(), lambda t: None)
    g.start()
    yield g
    g.stoppa()
    g.join(3)
    assert not g.is_alive() and not any(i.oppen or u.oppen for i, u in g.dator.par)


def test_tangenterna_oppnar_mikrofonen(slapp):
    d = slapp.dator
    time.sleep(0.1)
    assert d.par == [], "mikrofonen ska vara stängd i vila"
    d.nere = d.lyssnar = True
    assert vanta(lambda: d.par and d.par[0][1].antal > 5)
    d.nere = False
    time.sleep(0.3)
    assert d.par[0][0].oppen, "Wispr lyssnar fortfarande"
    d.lyssnar = False
    assert vanta(lambda: not d.par[0][0].oppen)
    assert len(d.par) == 1


def test_wispr_borjar_aldrig_lyssna(slapp):
    d = slapp.dator
    d.nere = True
    assert vanta(lambda: d.par and not d.par[0][0].oppen)
    time.sleep(0.2)
    assert len(d.par) == 1, "samma tryck ska inte öppna mikrofonen igen"


def test_klockan_gar_fore(slapp):
    d = slapp.dator
    d.nere = d.lyssnar = True
    assert vanta(lambda: d.par)
    slapp.dikterare.pagar = True
    assert vanta(lambda: not d.par[0][0].oppen)
    d.nere = False
    time.sleep(0.1)
    slapp.dikterare.pagar = False   # dikteringen är klar men Wispr lyssnar en stund till
    time.sleep(0.2)
    assert len(d.par) == 1, "rummet ska inte höras i slutet av en diktering från klockan"
    d.lyssnar = False
    time.sleep(0.15)
    d.nere = True
    assert vanta(lambda: len(d.par) == 2)


def test_motet_hors_igen_efter_en_diktering_fran_klockan(slapp, monkeypatch):
    monkeypatch.setattr(genomslapp, "LYSSNAR_VIDARE", 0.5)
    d = slapp.dator
    d.lyssnar = True   # Notetaker spelar in ett möte
    assert vanta(lambda: d.par and d.par[0][1].antal > 5)
    slapp.dikterare.pagar = True
    assert vanta(lambda: not d.par[0][0].oppen)
    time.sleep(0.1)
    slapp.dikterare.pagar = False
    time.sleep(0.25)
    assert len(d.par) == 1, "slutet av dikteringen förblir rent"
    assert vanta(lambda: len(d.par) == 2 and d.par[1][1].antal > 5), "Wispr lyssnar vidare, så det är ett möte"


def test_motet_hors_igen_nar_klockan_nekas(slapp, monkeypatch):
    monkeypatch.setattr(genomslapp, "LYSSNAR_VIDARE", 0.5)
    d = slapp.dator
    d.lyssnar = True
    assert vanta(lambda: d.par and d.par[0][1].antal > 5)
    ut = d.par[0][1]

    def stang():   # datorn är låst: dikteringen nekas och är slut innan ljudet har hunnit stängas
        slapp.dikterare.pagar = ut.oppen = False
    ut.stang = stang
    slapp.dikterare.pagar = True
    assert vanta(lambda: len(d.par) == 2 and d.par[1][1].antal > 5)


def test_genomslappet_avstangt_i_menyn(slapp):
    slapp.pa.clear()
    time.sleep(0.05)
    slapp.dator.nere = slapp.dator.lyssnar = True
    time.sleep(0.2)
    assert slapp.dator.par == []


def test_upptagen_mikrofon_stoppar_inte_tradan(slapp):
    d = slapp.dator
    d.fel = win.WinFel("mikrofonen är upptagen")
    d.nere = d.lyssnar = True
    time.sleep(0.15)
    d.fel, d.nere, d.lyssnar = None, False, False
    time.sleep(0.15)
    d.nere = d.lyssnar = True
    assert vanta(lambda: d.par)


# ---- HK-47

class LatsasServer(http.server.BaseHTTPRequestHandler):
    svar, sett = {}, []

    def _svara(self):
        kropp = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        self.sett.append((self.command, self.path, self.headers.get("X-HK47"), self.headers.get("Content-Type"), kropp))
        status, data = self.svar[self.path]
        data = data if isinstance(data, bytes) else json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    do_GET = do_POST = _svara

    def log_message(self, *a):
        pass


@pytest.fixture
def hk():
    LatsasServer.svar, LatsasServer.sett = {}, []
    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), LatsasServer)
    threading.Thread(target=s.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
    yield hk47.HK47(s.server_port), LatsasServer.svar, LatsasServer.sett
    s.shutdown()
    s.server_close()


def test_hk_tolkar_tal(hk, tmp_path):
    klient, svar, sett = hk
    svar["/api/diktat"] = (200, {"text": " Hej där "})
    assert klient.tolka(b"\1\2" * 1600) == "Hej där"
    metod, _, rubrik, typ, kropp = sett[0]
    assert (metod, rubrik, typ) == ("POST", "1", "audio/wav")
    (tmp_path / "a.wav").write_bytes(kropp)
    with wave.open(str(tmp_path / "a.wav")) as w:
        assert (w.getframerate(), w.getnchannels(), w.getsampwidth(), w.getnframes()) == (16000, 1, 2, 1600)


@pytest.mark.parametrize("text, kort", [("Hur går det?", True), ("/status", False), ("Lägg till: köp mjölk", False),
                                        ("lägg till en rad", False), ("Läget?", True)])
def test_hk_fragor(hk, text, kort):
    klient, svar, sett = hk
    svar["/api/chatt"] = (200, {"id": "c-9"})
    assert klient.fraga(text) == "c-9"
    skickat = json.loads(sett[0][4])
    assert skickat["med"] == ["hk47"] and skickat["text"] == text + (hk47.KORT if kort else "")


def test_hk_far_skarmbilden_fore_fragan(hk):
    klient, svar, sett = hk
    svar["/api/bild"], svar["/api/chatt"] = (200, {"bild": "ab.png", "storlek": 3}), (200, {"id": "c-9"})
    assert klient.fraga("Vad är det här?", b"\x89PNG") == "c-9"
    assert [s[1] for s in sett] == ["/api/bild", "/api/chatt"] and {s[2] for s in sett} == {"1"}
    assert base64.b64decode(json.loads(sett[0][4])["data"]) == b"\x89PNG"
    skickat = json.loads(sett[1][4])
    assert skickat["bilder"] == ["ab.png"] and skickat["text"] == "Vad är det här?" + hk47.KORT_BILD
    svar["/api/bild"] = (400, {"fel": "Bilden är för stor"})
    with pytest.raises(hk47.HKFel, match="för stor"):
        klient.fraga("igen", b"x")
    assert len(sett) == 3, "utan skärmbilden skickas inte frågan"


# ---- skärmbilden

def _las_png(data):
    """(bredd, höjd, rader) ur en PNG med ett filter av typ noll."""
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    i, bitar = 8, {}
    while i < len(data):
        n, namn = struct.unpack(">I4s", data[i:i + 8])
        assert struct.unpack(">I", data[i + 8 + n:i + 12 + n])[0] == zlib.crc32(data[i + 4:i + 8 + n])
        bitar[namn] = data[i + 8:i + 8 + n]
        i += 12 + n
    b, h = struct.unpack(">II", bitar[b"IHDR"][:8])
    ra = zlib.decompress(bitar[b"IDAT"])
    assert len(ra) == h * (b * 3 + 1)
    return b, h, [ra[y * (b * 3 + 1) + 1:(y + 1) * (b * 3 + 1)] for y in range(h)]


def test_png_har_ratt_farger_och_rader():
    # Windows lagrar blå, grön, röd och fyller ut varje rad till jämna fyra byte
    rad1, rad2 = bytes([1, 2, 3, 4, 5, 6, 7, 8, 9]) + b"\xee" * 3, bytes(range(10, 19)) + b"\xee" * 3
    b, h, rader = _las_png(skarmbild.png(3, 2, rad1 + rad2))
    assert (b, h) == (3, 2)
    assert rader == [bytes([3, 2, 1, 6, 5, 4, 9, 8, 7]), bytes([12, 11, 10, 15, 14, 13, 18, 17, 16])]


def test_skarmbilden_krymps_men_forstoras_aldrig():
    assert skarmbild.passa(1920, 1200, 2560) == (1920, 1200)
    assert skarmbild.passa(5120, 1440, 2560) == (2560, 720)
    assert skarmbild.passa(1440, 5120, 1600) == (450, 1600)


def test_for_stor_skarmbild_tas_om_mindre(monkeypatch):
    kanter = []
    monkeypatch.setattr(win, "skarmen_last", lambda: False)
    monkeypatch.setattr(skarmbild, "_aktiv_skarm", lambda: (0, 0, 100, 100))
    monkeypatch.setattr(skarmbild, "_las", lambda yta, kant: kanter.append(kant) or (kant, 0, b""))
    monkeypatch.setattr(skarmbild, "png", lambda b, h, d: bytes(b))
    monkeypatch.setattr(skarmbild, "MAX_BYTE", 1600)
    assert len(skarmbild.ta()) == 1600 and kanter == [2560, 1600]
    monkeypatch.setattr(skarmbild, "MAX_BYTE", 10)
    with pytest.raises(win.WinFel, match="för stor"):
        skarmbild.ta()


def test_ingen_skarmbild_av_en_last_skarm(monkeypatch):
    monkeypatch.setattr(win, "skarmen_last", lambda: True)
    monkeypatch.setattr(skarmbild, "_las", lambda *a: pytest.fail("skärmen lästes"))
    with pytest.raises(win.WinFel, match="låst"):
        skarmbild.ta()


def test_hk_svar_paras_ihop_med_fragan(hk):
    klient, svar, _ = hk
    svar["/api/chatt"] = (200, {"leverans": {"c-1": {"hk47": {"status": "svarar"}}}, "svar": [
        {"svar_pa": "c-0", "fran": "hk47", "text": "gammalt"}, {"svar_pa": "c-1", "fran": "annan", "text": "fel"}]})
    ut = []
    t = threading.Thread(target=lambda: ut.append(klient.svar("c-1", lambda: False, 0.02)))
    t.start()
    time.sleep(0.15)
    assert ut == []
    svar["/api/chatt"] = (200, {"svar": [{"svar_pa": "c-1", "fran": "hk47", "text": "rätt "}]})
    t.join(3)
    assert ut == ["rätt"]
    assert klient.svar("c-1", lambda: True) is None


def test_hk_fel_blir_begripliga(hk, monkeypatch):
    klient, svar, _ = hk
    for status, data, text in ((429, {"fel": "För många frågor"}, "För många frågor"), (500, b"<html>", "fel 500"),
                               (200, b"inte json", "oväntat"), (200, [1], "oväntat"), (200, {}, "tog inte emot")):
        svar["/api/chatt"] = (status, data)
        with pytest.raises(hk47.HKFel, match=text):
            klient.fraga("hej")
    svar["/api/chatt"] = (200, {"leverans": {"c-1": {"hk47": {"status": "fel", "fel": "kvoten är slut"}}}})
    with pytest.raises(hk47.HKFel, match="kvoten är slut"):
        klient.svar("c-1", lambda: False, 0.01)
    svar["/api/chatt"] = (200, {})
    monkeypatch.setattr(hk47, "SVARSTID", 0.1)
    with pytest.raises(hk47.HKFel, match="i tid"):
        klient.svar("c-1", lambda: False, 0.01)


def test_hk_ar_inte_igang():
    klient = hk47.HK47(1)
    t0 = time.monotonic()
    assert not klient.igang() and time.monotonic() - t0 < 1
    with pytest.raises(hk47.HKFel, match="inte igång"):
        klient.fraga("hej")


def test_hk_rost(hk):
    klient, svar, sett = hk
    svar["/api/tal-delar"], svar["/api/tal"] = (200, {"delar": ["ett", "två"]}), (200, b"\xff\xf3mp3")
    assert klient.delar("ett två") == ["ett", "två"] and klient.tal("ett") == b"\xff\xf3mp3"
    assert json.loads(sett[1][4]) == {"text": "ett", "klang": "droid"}


# ---- lyssnar Wispr?

class LatsasRegister:
    """Så mycket av winreg som avläsningen av Wispr använder. Nycklarna är namn -> (starttid, stopptid)."""
    HKEY_CURRENT_USER = None

    def __init__(self, nycklar):
        self.nycklar, self.listningar = nycklar, 0

    @contextlib.contextmanager
    def OpenKey(self, _, namn):
        kort = namn.removeprefix(win.WisprMick.NYCKEL).removeprefix("\\")
        if kort and kort not in self.nycklar:
            raise FileNotFoundError(namn)
        yield kort

    def QueryInfoKey(self, _):
        return len(self.nycklar), 0, len(self.nycklar)

    def EnumKey(self, _, i):
        self.listningar += i == 0
        return list(self.nycklar)[i]

    def QueryValueEx(self, kort, varde):
        return self.nycklar[kort][varde.endswith("Stop")], 11


def test_wispr_foljs_genom_en_uppdatering(monkeypatch):
    monkeypatch.setattr(win, "wispr_startad", lambda: 55)
    reg = LatsasRegister({"C:#app-%d#Wispr Flow.exe" % i: (i, i) for i in range(1, 50)})
    reg.nycklar["C:#annat.exe"] = (99, 0)
    mick = win.WisprMick()
    mick.r = reg
    assert mick.lage() == (True, False, 49) == mick.lage() and reg.listningar == 1
    reg.nycklar["C:#app-49#Wispr Flow.exe"] = (60, 0)
    assert mick.lage() == (True, True, 60)
    reg.nycklar["C:#app-49#Wispr Flow.exe"] = (60, 61)
    reg.nycklar["C:#app-50#Wispr Flow.exe"] = (70, 0)   # Wispr har uppdaterats och lyssnar för första gången
    assert mick.lage() == (True, True, 70)


@pytest.mark.parametrize("startad, oppen", [(None, False), (61, False), (59, True)])
def test_kvarglomd_stopptid_raknas_inte(monkeypatch, startad, oppen):
    """Efter ett strömavbrott står det att Wispr lyssnar. Det gäller bara om Wispr har varit igång sedan dess."""
    monkeypatch.setattr(win, "wispr_startad", lambda: startad)
    mick = win.WisprMick()
    mick.r = LatsasRegister({"C:#app-1#Wispr Flow.exe": (60, 0), "C:#app-2#Wispr Flow.exe": (50, 51)})
    assert mick.lage() == (True, oppen, 60)


def test_processens_starttid():
    fore = win.process_startad(os.getpid())
    sekunder = fore / 1e7 - 11644473600   # från år 1601 till 1970
    assert 0 <= time.time() - sekunder < 3600 and win.process_startad(0) is None


# ---- Wisprs kortkommandon

@pytest.fixture
def wispr(tmp_path, monkeypatch):
    fil = tmp_path / "config.json"
    monkeypatch.setattr(win, "_wisprs_installningar", lambda: fil)
    monkeypatch.setattr(win.Genvagar, "KOLL_SEK", 0)

    def skriv(**genvagar):
        fil.write_text(json.dumps({"prefs": {"user": {"shortcuts": {v: k for k, v in genvagar.items()}}}}))
        os.utime(fil, ns=(time.time_ns(), time.monotonic_ns()))
    return fil, skriv


def test_nytt_kortkommando_i_wispr_foljs(wispr, monkeypatch):
    fil, skriv = wispr
    skriv(ptt="162+91")
    logg, nere = [], set()
    g = win.Genvagar(logg.append)
    d, slapp = mottagare.diktering.Dator(g, LatsasMikrofoner()), genomslapp.Dator(g, LatsasMikrofoner())
    for namn, svar in (("skarmen_last", False), ("wispr_igang", True), ("hitta_kabel", (0, "", "")),
                       ("modifierare_nere", False)):
        monkeypatch.setattr(win, namn, lambda s=svar: s)
    monkeypatch.setattr(win, "nedtryckta", lambda koder: set(koder) <= nere)
    assert d.hinder() is None and d.tangenter.koder == [162, 91]
    skriv(ptt="163+119")
    nere |= {163, 119}
    assert slapp.nedtryckt() and d.hinder() is None
    assert d.tangenter.koder == [163, 119]
    assert "höger Ctrl + F8" in logg[-1]
    for trasigt in ("{", "[]", '{"prefs": {}}'):   # Wispr håller på att skriva filen
        fil.write_text(trasigt)
        assert d.hinder() is None and d.tangenter.koder == [163, 119]
    skriv(ptt="65")   # en vanlig bokstav får aldrig hållas nere
    assert d.hinder() is None and d.tangenter.koder == [163, 119]
    assert any("diktering kan inte användas" in r for r in logg)
    fil.unlink()
    assert d.hinder() is None and d.tangenter.koder == [163, 119]


def test_stangda_tangenter_gar_inte_att_trycka():
    tryckt = []
    k = win.Kortkommando([162, 91], lambda vk, upp: tryckt.append((vk, upp)))
    k.tryck()
    k.byt([163])
    assert k.koder == [162, 91], "nedtryckta tangenter får inte bytas"
    k.stang()
    assert not k.nere and tryckt[-2:] == [(162, True), (91, True)]
    with pytest.raises(win.WinFel):
        k.tryck()
    assert not k.nere and len(tryckt) == 4


def test_wispr_ar_okand_utan_nycklar():
    mick = win.WisprMick()
    mick.r = LatsasRegister({"C:#annat.exe": (99, 0)})
    assert mick.lage() == (False, False, 0)


# ---- valen, autostart och menyn

def test_installningar(tmp_path, monkeypatch):
    monkeypatch.setattr(installningar, "FIL", tmp_path / "i.json")
    assert installningar.las() == installningar.STANDARD
    installningar.satt(hk47_port=4747)
    assert installningar.las() == {**installningar.STANDARD, "hk47_port": 4747}
    for trasigt in ('{"hk47_port": "x", "bada_mikrofonerna": 1}', "[]", "{", '{"hk47_port": true}'):
        installningar.FIL.write_text(trasigt)
        assert installningar.las() == installningar.STANDARD


def test_autostart(tmp_path, monkeypatch):
    monkeypatch.setattr(autostart, "genvag", lambda: tmp_path / "Klockmick.lnk")
    assert not autostart.pa()
    autostart.satt(True)
    assert autostart.pa() and "klockmick.py".encode("utf-16-le") in (tmp_path / "Klockmick.lnk").read_bytes()
    assert autostart.pythonw().is_file()
    autostart.satt(False)
    autostart.satt(False)
    assert not autostart.pa()


def test_autostarten_slas_pa_en_gang(tmp_path, monkeypatch):
    """Första starten slår på den. Stänger man av den i menyn ska nästa start låta den vara av."""
    monkeypatch.setattr(installningar, "FIL", tmp_path / "i.json")
    monkeypatch.setattr(autostart, "genvag", lambda: tmp_path / "Klockmick.lnk")
    mottagare._forsta_autostarten()
    assert autostart.pa()
    mottagare.valj_autostart(False)
    mottagare._forsta_autostarten()
    assert not autostart.pa()


def test_menyn_foljer_laget(tmp_path, monkeypatch, knapp):
    monkeypatch.setattr(installningar, "FIL", tmp_path / "i.json")
    monkeypatch.setattr(autostart, "genvag", lambda: tmp_path / "finns inte.lnk")
    m = mottagare.Mottagare()
    m.nav = latsasnav(LatsasDator(), lambda t: None)
    m.knapp = m.nav.knapp = knapp
    meny = mottagare.Meny(m, lambda: (True, []))

    def valj(text):
        next(r for r in meny.rader() if r[0] and r[0].startswith(text))[2]()
    assert "godkänt nät" in meny.lage()[2]
    m.nav.anslutning = object()
    assert meny.lage()[0] == ikon.ANSLUTEN
    valj("Mikrofonen")
    assert meny.lage()[0] == ikon.TYST and knapp.av
    valj("Mikrofonen")
    assert not knapp.av
    knapp.ljud.enheter["inbyggd"][1] = knapp.ljud.enheter["headset"][1] = True   # avstängda i Windows
    assert not next(r for r in meny.rader() if r[0] == "Mikrofonen är på")[1]
    valj("Mikrofonen")
    assert not avstangda(knapp)
    valj("HK-47 på port 4747")
    assert m.hk.port == 4747 and installningar.las()["hk47_port"] == 4747
    valj("Släpp fram")
    assert not m.genomslapp.pa.is_set() and not installningar.las()["bada_mikrofonerna"]
    valj("Pausa")
    assert m.paus.is_set() and "pausad" in meny.lage()[2]


def test_upptagen_port_syns_och_tas_over(tmp_path, monkeypatch, knapp):
    """En äldre Klockmick håller porten: ikonen säger det, loggen får en rad, och porten tas över när den blir ledig."""
    rader = []
    monkeypatch.setattr(mottagare, "logg", rader.append)
    monkeypatch.setattr(installningar, "FIL", tmp_path / "i.json")
    m = mottagare.Mottagare()
    m.knapp = m.nav.knapp = knapp
    meny = mottagare.Meny(m, lambda: (True, []))
    with socket.socket() as gammal:
        gammal.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        gammal.bind(("127.0.0.1", 0))
        gammal.listen()
        nat = types.SimpleNamespace(ip="127.0.0.1")
        m.server = server.Server(None, b"", b"", m.nav, rader.append, gammal.getsockname()[1])
        for _ in range(3):
            assert m._byt_nat(m.server, nat, "fel") == "fel"
        assert len(rader) == 1 and "upptagen" in rader[0]
        assert meny.lage()[0] == ikon.FEL and "Stäng den andra Klockmick" in meny.lage()[2]
    try:
        assert m._byt_nat(m.server, nat, "fel") is nat
        assert "väntar på klockan" in meny.lage()[2]
    finally:
        m.server.stang()
    m._byt_nat(m.server, None, "fel")
    assert "godkänt nät" in meny.lage()[2]


def test_avslutet_vantar_in_aterstallningen(tmp_path, monkeypatch, knapp):
    """Huvudtråden får inte avsluta programmet medan fönstrets tråd slår på mikrofonen och släpper tangenterna."""
    m = mottagare.Mottagare()
    m.dator, m.knapp = LatsasDator(), knapp
    m.dator.tangenter.tryck()
    knapp.satt(False)

    def langsam(ident, av, riktig=knapp.ljud.satt):
        time.sleep(0.2)
        return riktig(ident, av)
    monkeypatch.setattr(knapp.ljud, "satt", langsam)
    threading.Thread(target=m.stang).start()
    assert m.slut.wait(2)
    m.stang()
    assert not avstangda(knapp) and not m.dator.nere()
    with pytest.raises(win.WinFel):
        m.dator.tangenter.tryck()


def test_langsam_tolk_stoppar_inte_vakten(knapp):
    """Sparade anteckningar kan ta minuter att tolka. Ett nytt headset ska tystas under tiden."""
    nav = latsasnav(LatsasDator(), lambda t: None)
    nav.knapp, slut, klart, omgangar = knapp, threading.Event(), threading.Event(), []

    def skriv_ut():
        omgangar.append(1)
        klart.wait(10)
    nav.anteckningar.skriv_ut_vantande = skriv_ut
    knapp.satt(False)
    threading.Thread(target=nav.vakta, args=(slut,), daemon=True).start()
    assert vanta(lambda: omgangar)
    knapp.ljud.enheter["ny"] = ["Nytt headset", False, set()]
    try:
        assert vanta(lambda: "ny" in avstangda(knapp), 3)
        nav._skriv_ut_vantande()
        assert len(omgangar) == 1, "en omgång i taget"
    finally:
        klart.set()
        slut.set()


# ---- fasta ljud
def _skal(ljud=b"RIFF\x10\x00\x00\x00WAVEfmt ljudet"):
    """En ljudfil som spelet har den: ett skal på 470 byte före det riktiga ljudet."""
    return b"\xff\xf3\x60\xc4" + b"U" * 466 + ljud


def test_klipp_valjs_ur_mappen(tmp_path):
    mapp = tmp_path / "redo"
    mapp.mkdir()
    k = klipp.Klipp(tmp_path, valj=lambda filer: filer[0])
    assert k.valj(klipp.REDO) is None, "en tom mapp är tyst"
    (mapp / "a.wav").write_bytes(b"a")
    (mapp / "b.MP3").write_bytes(b"b")
    (mapp / "c.txt").write_bytes(b"inget ljud")
    (mapp / "d.wav").write_bytes(b"")
    (mapp / "e.wav").write_bytes(bytes(klipp.MAX_KLIPP + 1))
    assert [k.valj(klipp.REDO) for _ in range(4)] == [b"a", b"b", b"a", b"b"], "samma klipp kommer inte två gånger i rad"
    assert k.valj("..") is None and k.valj(klipp.FEL) is None
    assert k.antal()[klipp.REDO] == 2


def test_replikerna_hamtas_ur_spelet(tmp_path):
    spel, mal = tmp_path / "spel", tmp_path / "ljud"
    (spel / "streamsounds").mkdir(parents=True)
    alla = [n for namn in klipp.KOTOR.values() for n in namn]
    for n in alla[1:]:
        (spel / "streamsounds" / ("P_hk47_%s.wav" % n.upper())).write_bytes(_skal())
    kopierade, saknas = klipp.hamta_kotor(spel, mal)
    assert (kopierade, saknas) == (len(alla) - 1, alla[:1])
    assert (mal / "antecknat" / "hk47-slock.wav").read_bytes() == b"RIFF\x10\x00\x00\x00WAVEfmt ljudet"
    assert sum(klipp.Klipp(mal).antal().values()) == kopierade
    (spel / "streamsounds" / "P_hk47_slock.wav").write_bytes(b"inget ljud")
    with pytest.raises(klipp.Spelfel):
        klipp.hamta_kotor(spel, mal)
    with pytest.raises(klipp.Spelfel):
        klipp.hitta_spelet(tmp_path / "finns-inte")


def test_kommandot_ljud_sager_vad_som_hande(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(klipp, "MAPP", tmp_path / "ljud")
    monkeypatch.setattr(klipp, "SPELMAPPAR", ())
    assert klipp.kor() == 1 and "Hittade inte" in capsys.readouterr().out


# ---- egna knappar
@pytest.mark.parametrize("text, koder", [
    ("win+d", [0x5B, 0x44]), ("Ctrl + Shift + M", [0xA2, 0xA0, 0x4D]), ("spela", [0xB3]), ("nästa", [0xB0]),
    ("nasta", [0xB0]), ("ljud  av", [0xAD]), ("alt+f4", [0xA4, 0x73]), ("f24", [0x87]), ("ctrl+1", [0xA2, 0x31]),
    ("shift+vänster", [0xA0, 0x25]), ("win", [0x5B]), ("mellanslag", [0x20])])
def test_tangenter_tolkas(text, koder):
    assert knappar.tolka_tangenter(text) == koder


@pytest.mark.parametrize("text", ["a", "shift+a", "7", "ctrl+a+b", "ctrl+ctrl+a", "f25", "ctrl+å", "", "ctrl+", "hej",
                                  "ctrl+ab", "win+lås"])
def test_tangenter_som_skulle_skriva_text_nekas(text):
    with pytest.raises(knappar.Knappfel):
        knappar.tolka_tangenter(text)


def test_tangenterna_slapps_fast_ett_tryck_gar_fel():
    tryckta = []

    def skicka(vk, upp):
        tryckta.append((vk, upp))
        if (vk, upp) == (0x44, False):
            raise win.WinFel("låtsasfel")
    with pytest.raises(win.WinFel):
        knappar.tryck_tangenter([0x5B, 0xA0, 0x44], skicka)
    assert tryckta[3:] == [(0x44, True), (0xA0, True), (0x5B, True)], "allt som trycktes ned är släppt"


def test_knappfilen_las_och_fel_hoppas_over(tmp_path):
    fil = tmp_path / "knappar.json"
    assert knappar.las(fil) == ([], []), "utan fil finns inga knappar och inget fel"
    poster = [{"namn": "Ett", "tangenter": "win+d"}, {"namn": "Skriver", "tangenter": "a"}, "inget objekt",
              {"namn": "Ett", "tangenter": "f5"}, {"namn": "För långt namn", "tangenter": "f5"},
              {"namn": "Båda", "tangenter": "f5", "öppna": "calc.exe"}, {"namn": "Inget"},
              {"namn": "Okänt", "tangenter": "f5", "kör": "x"}, {"namn": "Skal", "öppna": "cmd /c dir"},
              {"namn": "Schema", "öppna": "file://c/x"}, {"namn": "Arg", "öppna": "https://example.com", "argument": ["x"]},
              {"namn": "Tangentarg", "tangenter": "f5", "argument": ["x"]}, {"namn": "Rel", "öppna": "mapp\\x.exe"},
              {"namn": "Tom", "öppna": ""}, {"namn": " ", "tangenter": "f5"}, {"namn": 7, "tangenter": "f5"}]
    fil.write_bytes(b"\xef\xbb\xbf" + json.dumps(poster, ensure_ascii=False).encode())   # Anteckningar sparar med BOM
    egna, fel = knappar.las(fil)
    assert [k.namn for k in egna] == ["Ett"] and len(fel) == len(poster) - 1
    assert fel[0].startswith("Knapp 2:") and "finns redan" in fel[2]
    fil.write_text(json.dumps([{"namn": "K%d" % i, "tangenter": "f%d" % i} for i in range(1, 9)]), "utf-8")
    egna, fel = knappar.las(fil)
    assert len(egna) == knappar.MAX_KNAPPAR and len(fel) == 2 and "högst" in fel[0]
    for trasig in ("{", '{"namn": "x"}', "\xff"):
        fil.write_bytes(trasig.encode("latin-1"))
        assert knappar.las(fil)[0] == [] and len(knappar.las(fil)[1]) == 1


def test_vaxla_till_och_lightshot_i_filen(tmp_path):
    exe = tmp_path / "app.exe"
    exe.write_bytes(b"MZ")
    fil = tmp_path / "knappar.json"
    ratt = [{"namn": "App", "växla till": "riktig.exe", "öppna": str(exe)}, {"namn": "Klipp", "tangenter": "Lightshot"}]
    fel = [{"namn": "Utan", "växla till": "riktig.exe"}, {"namn": "Väg", "växla till": "c:\\x\\a.exe", "öppna": str(exe)},
           {"namn": "Typ", "växla till": 7, "öppna": str(exe)}, {"namn": "Skript", "växla till": "a.cmd", "öppna": str(exe)},
           {"namn": "Tangent", "växla till": "a.exe", "tangenter": "f5"},
           {"namn": "Webb", "växla till": "a.exe", "öppna": "https://example.com"}]
    fil.write_text(json.dumps(ratt + fel, ensure_ascii=False), "utf-8")
    egna, felrader = knappar.las(fil)
    assert [k.namn for k in egna] == ["App", "Klipp"] and len(felrader) == len(fel)
    d = LatsasDator()
    try:
        k = knappar.Knappar(fil, d._tangent, d.oppna, vaxla=d.vaxla, lightshot=lambda: [0xDC])
        k.tryck(egna[0])
        assert d.oppnade == [(str(exe), ())] and not d.framme, "programmet är stängt och startas"
        d.oppna_program.add("riktig.exe")
        k.tryck(egna[0])
        assert len(d.oppnade) == 1 and d.framme == ["riktig.exe"], "programmet är öppet och tas fram"
        k.tryck(egna[1])
        assert [h for h in d.handelser if 0xDC in h] == [("ner", 0xDC), ("upp", 0xDC)]
    finally:
        d.stang()


class LatsasFonster:
    """Windows med ett fönster som kommer fram först efter några försök."""

    def __init__(self, forsok):
        self.kvar, self.framme, self.minimerat, self.aterstallt = forsok, 1, True, False
        self.agare, self.dialog = {78: 77}, None   # 78 är en dialogruta som ägs av programmets fönster

    def IsIconic(self, hwnd):
        return self.minimerat

    def ShowWindowAsync(self, hwnd, hur):
        self.aterstallt = hur == 9

    def GetForegroundWindow(self):
        return self.framme

    def GetAncestor(self, hwnd, hur):
        return self.agare.get(hwnd, hwnd) if hur == 3 else None

    def SetForegroundWindow(self, hwnd):
        self.kvar -= 1
        if self.kvar == 0:
            self.framme = self.dialog or hwnd


def test_vaxla_tar_fram_fonstret(monkeypatch):
    monkeypatch.setattr(program, "_far_byta_fonster", lambda: None)
    monkeypatch.setattr(program, "FRAM_SEK", 0.3)
    monkeypatch.setattr(program, "hitta_fonster", lambda exe: None)
    assert program.vaxla("a.exe") is False
    monkeypatch.setattr(program, "hitta_fonster", lambda exe: 77)
    w = LatsasFonster(2)
    monkeypatch.setattr(program, "_user32", w)
    assert program.vaxla("a.exe") and w.framme == 77 and w.aterstallt
    w = LatsasFonster(1)
    w.dialog = 78
    monkeypatch.setattr(program, "_user32", w)
    assert program.vaxla("a.exe") and w.framme == 78, "programmets egen dialogruta räknas som programmet"
    monkeypatch.setattr(program, "_user32", LatsasFonster(1000))
    with pytest.raises(program.Programfel):
        program.vaxla("a.exe")


def test_fonster_soks_i_riktiga_windows():
    assert program.hitta_fonster("finns-inte-alls.exe") is None


def test_lightshot_trycker_aldrig_en_tangent_som_ingen_lyssnar_pa(tmp_path, monkeypatch):
    startade, lyssnar = [], []
    exe = tmp_path / "Lightshot.exe"
    monkeypatch.setattr(program, "LIGHTSHOT_EXE", exe)
    monkeypatch.setattr(program, "LIGHTSHOT_START_SEK", 0.0)
    monkeypatch.setattr(program, "_installt", lambda: (2 | 4, 0x2C))
    monkeypatch.setattr(program, "_lyssnas_pa", lambda flaggor, vk: bool(lyssnar))
    monkeypatch.setattr(os, "startfile", startade.append, raising=False)
    with pytest.raises(program.Programfel):
        program.lightshot()   # inte igång och inte installerat
    exe.write_bytes(b"MZ")
    monkeypatch.setattr(program.time, "sleep", lambda s: None)
    with pytest.raises(program.Programfel):
        program.lightshot()   # startar aldrig klart
    assert startade == [exe]
    monkeypatch.setattr(os, "startfile", lyssnar.append, raising=False)
    assert program.lightshot() == [0xA2, 0xA0, 0x2C], "startas och trycks när det lyssnar"
    assert program.lightshot() == [0xA2, 0xA0, 0x2C] and len(lyssnar) == 1, "startas inte en gång till"


def test_notetaker_trycker_wisprs_eget_kortkommando(tmp_path, monkeypatch):
    installningar = tmp_path / "config.json"
    monkeypatch.setattr(win, "_wisprs_installningar", lambda: installningar)
    monkeypatch.setattr(win, "wispr_igang", lambda: True)

    def satt(genvagar):
        installningar.write_text(json.dumps({"prefs": {"user": {"shortcuts": genvagar}}}), "utf-8")
    satt({"162+91": "ptt", "164+77+91": "open_meeting_recorder"})
    assert program.notetaker() == [0x5B, 0xA4, 0x4D], "Win först, så att den släpps sist, och M efter Alt"
    for genvagar in ({"162+91": "ptt"}, {"77": "open_meeting_recorder"}, {"160+77": "open_meeting_recorder"},
                     {"x+77": "open_meeting_recorder"}):
        satt(genvagar)
        with pytest.raises(program.Programfel):
            program.notetaker()   # inget kortkommando, eller ett som skulle skriva text
    installningar.unlink()
    with pytest.raises(program.Programfel):
        program.notetaker()
    satt({"164+77+91": "open_meeting_recorder"})
    monkeypatch.setattr(win, "wispr_igang", lambda: False)
    with pytest.raises(program.Programfel):
        program.notetaker()   # ingen lyssnar, så knappen får inte bli grön


def test_notetaker_i_filen(tmp_path):
    fil = tmp_path / "knappar.json"
    fil.write_text(json.dumps([{"namn": "Notetaker", "tangenter": "Notetaker"}]), "utf-8")
    egna, fel = knappar.las(fil)
    assert not fel and "Notetaker" in egna[0].gor
    d = LatsasDator()
    try:
        knappar.Knappar(fil, d._tangent, d.oppna, notetaker=lambda: [0x5B, 0xA4, 0x4D]).tryck(egna[0])
        assert d.handelser[-6:] == [("ner", 0x5B), ("ner", 0xA4), ("ner", 0x4D), ("upp", 0x4D), ("upp", 0xA4), ("upp", 0x5B)]
    finally:
        d.stang()


def test_mallen_gar_att_lasa(tmp_path):
    fil = tmp_path / "knappar.json"
    fil.write_text(json.dumps(knappar.MALL, ensure_ascii=False), "utf-8")
    egna, fel = knappar.las(fil)
    assert [k.namn for k in egna] == [p["namn"] for p in knappar.MALL] and not fel
    assert all(len(k.namn) <= knappar.MAX_NAMN and len(k.namn.encode()) < 256 for k in egna)


def test_oppna_gar_aldrig_genom_ett_skal(tmp_path, monkeypatch):
    startade, anrop = [], []
    monkeypatch.setattr(os, "startfile", startade.append, raising=False)
    monkeypatch.setattr(knappar.subprocess, "Popen", lambda *a, **k: anrop.append((a, k)))
    program = tmp_path / "program.exe"
    program.write_bytes(b"MZ")
    skript = tmp_path / "skript.cmd"
    skript.write_bytes(b"rem")
    knappar.oppna("https://example.com/a?b=c")
    knappar.oppna(str(program))
    knappar.oppna(str(program), ("--rapport", "a b & del"))
    assert startade == ["https://example.com/a?b=c", program]
    (lista,), nyckelord = anrop[0]
    assert lista == [str(program), "--rapport", "a b & del"] and not nyckelord.get("shell")
    with pytest.raises(knappar.Knappfel):
        knappar._kontrollera_mal(str(skript), ["x"])   # ett skript med argument skulle tolkas av cmd
    with pytest.raises(knappar.Knappfel):
        knappar.oppna(str(tmp_path / "finns-inte.exe"))
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PATH", os.pathsep.join([".", "", str(tmp_path / "bin")]))
    with pytest.raises(knappar.Knappfel):
        knappar.hitta("program.exe")   # den aktuella mappen genomsöks inte, inte heller som "." i PATH
    (tmp_path / "bin").mkdir()
    (tmp_path / "bin" / "verktyg.exe").write_bytes(b"MZ")
    assert knappar.hitta("verktyg") == tmp_path / "bin" / "verktyg.exe"


def test_knapparna_laser_om_filen_nar_den_andras(tmp_path):
    fil, logg = tmp_path / "knappar.json", []
    k = knappar.Knappar(fil, logg=logg.append)
    assert k.namn() == []
    fil.write_text('[{"namn": "Ett", "tangenter": "f13"}, {"namn": "Fel", "tangenter": "x"}]', "utf-8")
    assert k.namn() == ["Ett"] and k.namn() == ["Ett"] and len(logg) == 1, "felet loggas en gång per sparad fil"
    fil.unlink()
    assert k.namn() == []


def test_kommandot_knappar_skapar_mallen(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(knappar, "FIL", tmp_path / "knappar.json")
    monkeypatch.setattr(knappar.identitet, "MAPP", tmp_path)
    assert knappar.kor() == 0
    ut = capsys.readouterr().out
    assert "Skapade" in ut and "Skrivbord" in ut and "trycker win+d" in ut
    assert json.loads((tmp_path / "knappar.json").read_text("utf-8")) == knappar.MALL
    (tmp_path / "knappar.json").write_text('[{"namn": "Fel", "tangenter": "x"}]', "utf-8")
    assert knappar.kor() == 1 and "FEL  Knapp 1" in capsys.readouterr().out
