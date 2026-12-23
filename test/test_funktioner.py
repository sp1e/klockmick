"""Prov av lägena på klockan (skärmen, anteckning, HK-47, mikrofonen, uppdatering) över riktig TLS på 127.0.0.1."""
import hashlib
import json
import struct
import threading
import time

import pytest

from hjalp import RUTA, ansluten, ny_klocka, vanta

import anteckningar  # noqa: I100
import diktering
import klipp
import nav as navet
import server as srv
import uppdatering


def stangd(k):
    try:
        while True:
            k.las(3)
    except (ConnectionError, OSError):
        return True


# ---- skärmen

def _klocka(port, klockcert, version=navet.MED_SKARMBILD):
    k = ansluten(port, klockcert)
    k.skicka(srv.HEJ, version.to_bytes(4, "big"))
    k.nasta(srv.LAGE)
    return k


def _om_skarmen(k):
    k.prata(30, lage=bytes([diktering.SKARMEN]))
    k.skicka(srv.STOPP)


def test_skarmen_hela_vagen(miljo, klockcert):
    dator, sv, port, logg = miljo
    hk = sv.nav.hk
    k = _klocka(port, klockcert)
    k.prata(30, lage=bytes([diktering.SKARMEN]))
    time.sleep(0.2)
    assert dator.bilder == 0, "bilden tas när knappen släpps"
    k.skicka(srv.STOPP)
    nr, text = k.text(navet.HORDE_BILD)
    assert text == "Hur går det?" and k.resultat() == diktering.KLAR and dator.bilder == 1
    time.sleep(0.2)
    assert hk.fragor == [], "varken frågan eller bilden skickas utan bekräftelse"
    k.skicka(srv.HK_SKICKA, struct.pack(">H", nr))
    assert k.text(navet.SVAR) == (nr, "Utmärkt, Mästare.")
    assert hk.fragor == ["Hur går det?"] and hk.skickade_bilder == [b"bild 1"]
    assert sv.nav.samtal.bild is None and not dator.handelser, "bilden är borta och Wispr är orört"
    assert "Hur går det" not in "".join(logg)


def test_angrad_skarmbild_kastas(miljo, klockcert):
    _, sv, port, _ = miljo
    k = _klocka(port, klockcert)
    _om_skarmen(k)
    nr, _ = k.text(navet.HORDE_BILD)
    k.skicka(srv.HK_KASTA, struct.pack(">H", nr))
    k.text(navet.TOM)
    assert sv.nav.samtal.bild is None
    k.skicka(srv.HK_SKICKA, struct.pack(">H", nr))
    time.sleep(0.2)
    assert sv.nav.hk.fragor == []


def test_skarmbilden_foljer_inte_med_nasta_fraga(miljo, klockcert):
    _, sv, port, _ = miljo
    k = _klocka(port, klockcert)
    _om_skarmen(k)
    k.text(navet.HORDE_BILD)
    assert k.resultat() == diktering.KLAR
    nr, _ = _fraga(k)
    k.skicka(srv.HK_SKICKA, struct.pack(">H", nr))
    k.text(navet.SVAR)
    assert sv.nav.hk.skickade_bilder == [None]


def test_skarmen_nekas_nar_det_inte_gar(miljo, klockcert):
    dator, sv, port, _ = miljo
    k = _klocka(port, klockcert)
    dator.last = True
    _om_skarmen(k)
    assert k.resultat() == diktering.LAST
    dator.last = False
    k.prata(30, lage=bytes([diktering.SKARMEN]))
    time.sleep(0.2)
    dator.last = True   # skärmen låses medan du pratar
    k.skicka(srv.STOPP)
    assert k.resultat() == diktering.LAST
    dator.last, dator.bildfel = False, OSError("ingen skärm")
    _om_skarmen(k)
    assert k.resultat() == diktering.INGEN_BILD
    dator.bildfel, sv.nav.hk.pa = None, False
    _om_skarmen(k)
    assert k.resultat() == diktering.INGEN_HK
    assert dator.bilder == 0 and sv.nav.samtal.bild is None and sv.nav.hk.fragor == []


def test_gammal_klocka_far_ingen_skarmbild(miljo, klockcert):
    """Klockapp 1.1 säger inte att skärmbilden följer med, så där får läget vänta på uppdateringen."""
    dator, _, port, logg = miljo
    k = _klocka(port, klockcert, 2)
    _om_skarmen(k)
    assert k.resultat() == diktering.FEL and dator.bilder == 0
    assert any("nya klockappen" in r for r in logg)


def test_skarmbilden_gloms_nar_klockan_ar_borta(miljo, klockcert, monkeypatch):
    _, sv, port, _ = miljo
    k = _klocka(port, klockcert)
    _om_skarmen(k)
    k.text(navet.HORDE_BILD)
    k.s.close()
    assert vanta(lambda: sv.nav.samtal.till is None)
    sv.nav.samtal.stada()
    assert sv.nav.samtal.bild, "en kort stund utan klocka gör inget"
    monkeypatch.setattr(navet, "GAMMAL", 0)
    sv.nav.samtal.stada()
    assert sv.nav.samtal.bild is None


def test_okant_lage_stanger(miljo, klockcert):
    k = ansluten(miljo[2], klockcert)
    k.skicka(srv.START, b"\x04")
    assert stangd(k)


def test_fel_mikrofon_i_wispr_syns(miljo, klockcert):
    dator, _, port, _ = miljo
    dator.felmick = True
    k = ansluten(port, klockcert)
    k.prata(10)
    k.skicka(srv.STOPP)
    assert k.resultat() == diktering.FEL_MIKROFON


# ---- hej och läget

def test_gammal_klocka_far_inget_nytt(miljo, klockcert):
    _, sv, port, _ = miljo
    k = ansluten(port, klockcert)
    sv.nav.mikrofonen(False)
    for _ in range(8):
        k.skicka(srv.PING)
        assert k.las() == (srv.PONG, b"")
        time.sleep(0.1)


@pytest.mark.parametrize("typ, data", [(srv.MIK, b"\x00"), (srv.HK_SKICKA, b"\0\1"), (srv.HK_KASTA, b"\0\1"),
                                       (srv.HAMTA, bytes(4)), (srv.HK_TALA, b"\0\1")])
def test_nytt_kraver_hej(miljo, klockcert, typ, data):
    k = ansluten(miljo[2], klockcert)
    k.skicka(typ, data)
    assert stangd(k)


def test_laget_foljer_datorn(miljo, klockcert):
    dator, _, port, _ = miljo
    k, lage = ny_klocka(port, klockcert)
    assert lage[0] == navet.MIK_FINNS | navet.MIK_HORS | navet.HK_IGANG
    dator.last = True
    k.skicka(srv.PING)
    assert k.nasta(srv.LAGE)[0] & navet.LAST
    dator.last = False
    k.skicka(srv.PING)
    assert not k.nasta(srv.LAGE)[0] & navet.LAST


# ---- mikrofonknappen

def test_mikrofonen_av_och_pa(miljo, klockcert):
    _, sv, port, _ = miljo
    ljud = sv.nav.knapp.ljud
    k, _ = ny_klocka(port, klockcert)
    k.skicka(srv.MIK, b"\x00")
    assert not k.nasta(srv.LAGE)[0] & navet.MIK_HORS
    assert [av for _, av, _ in ljud.enheter.values()] == [True, True, False]   # kabeln rörs aldrig
    k.skicka(srv.MIK, b"\x01")
    assert k.nasta(srv.LAGE)[0] & navet.MIK_HORS
    assert not any(av for _, av, _ in ljud.enheter.values())


def test_mikrofonen_ar_av_fast_klockan_forsvinner(miljo, klockcert):
    _, sv, port, _ = miljo
    k, _ = ny_klocka(port, klockcert)
    k.skicka(srv.MIK, b"\x00")
    k.nasta(srv.LAGE)
    k.s.close()
    assert vanta(lambda: sv.nav.anslutning is None)
    assert sv.nav.knapp.av
    k, lage = ny_klocka(port, klockcert)
    assert not lage[0] & navet.MIK_HORS
    sv.nav.knapp.aterstall()


# ---- anteckningar

@pytest.fixture
def mappar(tmp_path, monkeypatch):
    monkeypatch.setattr(anteckningar, "MAPP", tmp_path / "klara")
    monkeypatch.setattr(anteckningar, "VANTAR", tmp_path / "vantar")
    return tmp_path


def _anteckna(k, rutor=30):
    k.prata(rutor, lage=bytes([diktering.ANTECKNA]))
    k.skicka(srv.STOPP)
    return k.resultat()


def test_anteckning_pa_last_dator(miljo, klockcert, mappar):
    dator, sv, port, logg = miljo
    dator.last = True
    sv.nav.hk.hor = "Ring bygget\nimorgon åtta"
    assert _anteckna(ansluten(port, klockcert)) == diktering.ANTECKNAT
    fil, = (mappar / "klara").glob("*.md")
    assert fil.read_text("utf-8").splitlines()[-1].endswith("** Ring bygget imorgon åtta")
    assert not dator.handelser, "en anteckning ska aldrig röra tangenterna"
    assert "bygget" not in "".join(logg), "innehållet ska inte hamna i loggen"


def test_anteckning_vantar_pa_tolken(miljo, klockcert, mappar):
    _, sv, port, _ = miljo
    sv.nav.hk.pa, sv.nav.hk.hor = False, "Köp kaffe"
    assert _anteckna(ansluten(port, klockcert)) == diktering.SENARE
    fil, = (mappar / "vantar").glob("*.bin")
    assert RUTA not in fil.read_bytes(), "ljudet ska vara krypterat"
    assert sv.nav.anteckningar.skriv_ut_vantande() == 0 and fil.exists()
    sv.nav.hk.pa = True
    assert sv.nav.anteckningar.skriv_ut_vantande() == 1 and not fil.exists()
    assert "Köp kaffe" in next((mappar / "klara").glob("*.md")).read_text("utf-8")


def test_anteckningen_overlever_tappad_kontakt(miljo, klockcert, mappar):
    k = ansluten(miljo[2], klockcert)
    k.prata(30, lage=bytes([diktering.ANTECKNA]))
    k.s.close()
    assert vanta(lambda: list((mappar / "klara").glob("*.md")))


def test_tyst_och_kort_anteckning(miljo, klockcert, mappar):
    _, sv, port, _ = miljo
    k = ansluten(port, klockcert)
    assert _anteckna(k, 5) == diktering.TYST
    sv.nav.hk.hor = ""
    assert _anteckna(k) == diktering.TYST
    assert not (mappar / "klara").exists()


def test_anteckning_som_inte_gar_att_spara(miljo, klockcert, mappar):
    (mappar / "klara").write_text("en fil där mappen skulle ligga")
    assert _anteckna(ansluten(miljo[2], klockcert)) == diktering.EJ_SPARAD


# ---- HK-47

def _fraga(k):
    k.prata(30, lage=bytes([diktering.HK]))
    k.skicka(srv.STOPP)
    return k.text(navet.HORDE)


def test_hk47_hela_vagen(miljo, klockcert):
    dator, sv, port, logg = miljo
    hk = sv.nav.hk
    k, _ = ny_klocka(port, klockcert)
    nr, text = _fraga(k)
    assert text == "Hur går det?" and k.resultat() == diktering.KLAR
    time.sleep(0.2)
    assert hk.fragor == [], "inget skickas utan bekräftelse"
    k.skicka(srv.HK_SKICKA, struct.pack(">H", nr))
    assert k.text(navet.VANTAR)[0] == nr
    assert k.text(navet.SVAR) == (nr, "Utmärkt, Mästare.")
    assert hk.fragor == ["Hur går det?"] and not dator.handelser
    assert "Hur går det" not in "".join(logg) and "Utmärkt" not in "".join(logg)


def _rost(k, nr):
    """Delarna av rösten fram till den tomma som avslutar."""
    k.skicka(srv.HK_TALA, struct.pack(">H", nr))
    delar, del_ = [], b""
    while True:
        data = k.nasta(srv.HK_LJUD)
        assert int.from_bytes(data[:2], "big") == nr
        if len(data) == 3:
            return delar
        del_ += data[3:]
        if data[2]:
            delar, del_ = delar + [del_], b""


def test_rosten_hamtas_nar_klockan_ber_om_den(miljo, klockcert):
    _, sv, port, _ = miljo
    hk = sv.nav.hk
    hk.delar = lambda text: ["a" * 700, "b" * 400, "c" * 400]   # den sista är längre än det som läses upp
    k, _ = ny_klocka(port, klockcert)
    nr, _ = _fraga(k)
    k.skicka(srv.HK_TALA, struct.pack(">H", nr))   # det finns inget svar att läsa än
    k.skicka(srv.HK_SKICKA, struct.pack(">H", nr))
    k.text(navet.SVAR)
    time.sleep(0.2)
    assert hk.inlasta == 0, "rösten kostar tecken och hämtas bara på begäran"
    assert _rost(k, nr) == [hk.mp3] * 2
    assert _rost(k, nr) == [hk.mp3] * 2 and hk.inlasta == 2
    nr, _ = _fraga(k)
    k.skicka(srv.HK_SKICKA, struct.pack(">H", nr))
    k.text(navet.SVAR)
    hk.pa = False
    hk.delar = lambda text: hk._kolla()
    assert _rost(k, nr) == [], "utan röst får klockan veta att inget kommer"


def test_rosten_till_ett_nytt_svar_kommer_fast_en_gammal_lases_in(miljo, klockcert):
    _, sv, port, _ = miljo
    hk, oppna = sv.nav.hk, threading.Event()
    riktig = hk.tal

    def tal(text):
        oppna.wait(5)
        return riktig(text) + text[:1].encode()
    hk.tal = tal
    k, _ = ny_klocka(port, klockcert)
    for svar in ("Första", "Andra"):
        hk.svaret = svar
        nr, _ = _fraga(k)
        k.skicka(srv.HK_SKICKA, struct.pack(">H", nr))
        k.text(navet.SVAR)
        k.skicka(srv.HK_TALA, struct.pack(">H", nr))
    time.sleep(0.2)
    oppna.set()
    data = b""
    while True:
        bit = k.nasta(srv.HK_LJUD)
        assert int.from_bytes(bit[:2], "big") == nr, "ljudet till det gamla svaret ska inte skickas"
        if len(bit) == 3:
            break
        data += bit[3:]
    assert data == hk.mp3 + b"A"


def test_rosten_borjar_om_fran_borjan(miljo, klockcert):
    """Klockan ber om rösten igen medan den andra delen läses in: den första ska komma en gång till."""
    _, sv, port, _ = miljo
    hk, oppna = sv.nav.hk, threading.Event()
    hk.delar = lambda text: ["a", "b"]
    hk.tal = lambda text: (text == "a" or oppna.wait(5)) and text.encode()
    k, _ = ny_klocka(port, klockcert)
    nr, _ = _fraga(k)
    k.skicka(srv.HK_SKICKA, struct.pack(">H", nr))
    k.text(navet.SVAR)
    for _ in range(2):
        k.skicka(srv.HK_TALA, struct.pack(">H", nr))
    threading.Timer(0.3, oppna.set).start()
    assert [k.nasta(srv.HK_LJUD)[3:] for _ in range(4)] == [b"a", b"a", b"b", b""]


def test_tolkningarna_ar_begransade(miljo, klockcert):
    _, sv, port, _ = miljo
    oppna, antal = threading.Event(), []
    sv.nav.hk.tolka = lambda pcm: antal.append(1) or oppna.wait(5) and "hej"
    k = ansluten(port, klockcert)
    for _ in range(navet.MAX_TOLKNINGAR + 2):
        k.prata(14, lage=bytes([diktering.HK]))
        k.skicka(srv.STOPP)
    assert [k.resultat() for _ in range(2)] == [diktering.UPPTAGEN] * 2
    assert len(antal) == navet.MAX_TOLKNINGAR
    oppna.set()
    assert [k.resultat() for _ in range(3)] == [diktering.KLAR] * 3
    assert vanta(lambda: sv.nav._tolkningar == 0)
    k.prata(5, lage=bytes([diktering.HK]))
    k.skicka(srv.STOPP)
    assert k.resultat() == diktering.TYST, "för kort för att vara tal"


def test_bara_den_visade_texten_skickas_en_gang(miljo, klockcert):
    _, sv, port, _ = miljo
    k, _ = ny_klocka(port, klockcert)
    nr, _ = _fraga(k)
    k.skicka(srv.HK_SKICKA, struct.pack(">H", nr + 1))
    for _ in range(3):
        k.skicka(srv.HK_SKICKA, struct.pack(">H", nr))
    k.text(navet.SVAR)
    time.sleep(0.2)
    assert len(sv.nav.hk.fragor) == 1


def test_angrad_fraga_skickas_aldrig(miljo, klockcert):
    _, sv, port, _ = miljo
    k, _ = ny_klocka(port, klockcert)
    nr, _ = _fraga(k)
    k.skicka(srv.HK_KASTA, struct.pack(">H", nr))
    k.text(navet.TOM)
    k.skicka(srv.HK_SKICKA, struct.pack(">H", nr))
    time.sleep(0.3)
    assert sv.nav.hk.fragor == []


def test_svaret_vantar_pa_klockan(miljo, klockcert):
    _, sv, port, _ = miljo
    sv.nav.hk.paus = 0.6
    k, _ = ny_klocka(port, klockcert)
    nr, _ = _fraga(k)
    k.skicka(srv.HK_SKICKA, struct.pack(">H", nr))
    k.text(navet.VANTAR)
    k.s.close()
    assert vanta(lambda: sv.nav.samtal.slag == navet.SVAR)
    k = ansluten(port, klockcert)
    k.skicka(srv.HEJ, (2).to_bytes(4, "big"))
    assert k.text(navet.SVAR) == (nr, "Utmärkt, Mästare.")


def test_ny_fraga_gar_fore_gammalt_svar(miljo, klockcert):
    _, sv, port, _ = miljo
    sv.nav.hk.paus = 0.8
    k, _ = ny_klocka(port, klockcert)
    nr, _ = _fraga(k)
    k.skicka(srv.HK_SKICKA, struct.pack(">H", nr))
    nr2, _ = _fraga(k)
    time.sleep(1.2)
    assert nr2 != nr and sv.nav.samtal.slag == navet.HORDE


def test_hk47_ar_borta(miljo, klockcert):
    _, sv, port, _ = miljo
    k, _ = ny_klocka(port, klockcert)
    nr, _ = _fraga(k)
    sv.nav.hk.pa = False
    k.skicka(srv.HK_SKICKA, struct.pack(">H", nr))
    assert k.text(navet.HK_FEL) == (nr, "HK-47 är inte igång")
    k.skicka(srv.START, bytes([diktering.HK]))
    assert k.resultat() == diktering.INGEN_HK


def test_gammalt_svar_visas_inte(miljo, klockcert, monkeypatch):
    _, sv, port, _ = miljo
    k, _ = ny_klocka(port, klockcert)
    nr, _ = _fraga(k)
    k.skicka(srv.HK_SKICKA, struct.pack(">H", nr))
    k.text(navet.SVAR)
    k.s.close()
    monkeypatch.setattr(navet, "GAMMAL", 0)
    time.sleep(0.05)
    k = ansluten(port, klockcert)
    k.skicka(srv.HEJ, (2).to_bytes(4, "big"))
    assert k.nasta(srv.HK_TEXT)[0] == navet.TOM


def test_lang_text_kapas_mellan_tecken(miljo, klockcert):
    _, sv, port, _ = miljo
    sv.nav.hk.svaret = "å" * 9000
    k, _ = ny_klocka(port, klockcert)
    nr, _ = _fraga(k)
    k.skicka(srv.HK_SKICKA, struct.pack(">H", nr))
    assert k.text(navet.SVAR)[1] == "å" * (navet.MAX_TEXT // 2)


# ---- uppdatering av klockappen

@pytest.fixture
def paket(tmp_path, monkeypatch):
    apk = bytes(range(256)) * 200
    monkeypatch.setattr(uppdatering, "APK", tmp_path / "a.apk")
    monkeypatch.setattr(uppdatering, "BESKRIVNING", tmp_path / "a.json")
    uppdatering.APK.write_bytes(apk)
    uppdatering.BESKRIVNING.write_text(json.dumps({"version": 7, "sha256": hashlib.sha256(apk).hexdigest()}))
    return apk


def _hamta(k, version):
    k.skicka(srv.HAMTA, struct.pack(">I", version))
    ver, storlek = struct.unpack(">II", (svar := k.nasta(srv.APP))[:8])
    data = b""
    while len(data) < storlek:
        data += k.nasta(srv.APP_BIT)
    return ver, data, svar[8:]


def test_klockan_hamtar_appen(miljo, klockcert, paket):
    k, lage = ny_klocka(miljo[2], klockcert)
    assert int.from_bytes(lage[1:], "big") == 7
    assert _hamta(k, 7) == (7, paket, hashlib.sha256(paket).digest())
    assert _hamta(k, 8) == (0, b"", bytes(32))


def test_hamtningar_ar_begransade(miljo, klockcert, paket):
    k, _ = ny_klocka(miljo[2], klockcert)
    assert [_hamta(k, 7)[0] for _ in range(5)] == [7, 7, 7, 0, 0]


def test_andrad_app_erbjuds_inte(miljo, klockcert, paket):
    uppdatering.APK.write_bytes(paket + b"x")
    k, lage = ny_klocka(miljo[2], klockcert)
    assert lage[1:] == bytes(4) and _hamta(k, 7)[0] == 0


def test_appen_i_mappen_stammer():
    """Den app som ligger i repot ska gå att erbjuda."""
    assert uppdatering.version() >= 2


# ---- fasta ljud
MED_KLIPP = navet.MED_KLIPP


def _ljud(sv, mapp, **filer):
    """Lägger ett klipp per tillfälle i en egen mapp och låter navet använda den."""
    for tillfalle, data in filer.items():
        (mapp / tillfalle.replace("_", "-")).mkdir(parents=True)
        (mapp / tillfalle.replace("_", "-") / "a.wav").write_bytes(data)
    sv.nav.fasta_ljud = klipp.Klipp(mapp)


def _klipp(k):
    """Nästa hela klipp, hopsatt av sina bitar."""
    ut = b""
    while True:
        data = k.nasta(srv.KLIPP)
        ut += data[1:]
        if data[0]:
            return ut


def _typer_till_pong(k):
    """Allt datorn har skickat fram till svaret på en ping."""
    k.skicka(srv.PING)
    typer = []
    while True:
        typ, _ = k.las()
        if typ == srv.PONG:
            return typer
        typer.append(typ)


def test_fasta_ljud_vid_varje_tillfalle(miljo, klockcert, mappar):
    _, sv, port, logg = miljo
    stort = b"RIFF" + bytes(range(256)) * 160   # större än en bit
    _ljud(sv, mappar / "ljud", ansluten=stort, redo=b"redo", skickat=b"skickat", skarmen=b"skarmen", fel=b"fel",
          antecknat=b"antecknat", mik_av=b"mik av")
    k = _klocka(port, klockcert, MED_KLIPP)
    assert _klipp(k) == stort, "klockan hälsas när den hittar datorn"
    k.skicka(srv.OPPNAT, bytes([diktering.HK]))
    assert _klipp(k) == b"redo"
    nr, _ = _fraga(k)
    k.skicka(srv.HK_SKICKA, struct.pack(">H", nr))
    assert _klipp(k) == b"skickat"
    assert k.text(navet.SVAR)[0] == nr
    _om_skarmen(k)
    nr, _ = k.text(navet.HORDE_BILD)
    k.skicka(srv.HK_SKICKA, struct.pack(">H", nr))
    assert _klipp(k) == b"skarmen"
    assert k.text(navet.SVAR)[0] == nr
    nr, _ = _fraga(k)
    sv.nav.hk.pa = False
    k.skicka(srv.HK_SKICKA, struct.pack(">H", nr))
    assert _klipp(k) == b"skickat" and _klipp(k) == b"fel"
    k.skicka(srv.MIK, b"\x00")
    assert _klipp(k) == b"mik av"
    k.skicka(srv.MIK, b"\x01")
    assert srv.KLIPP not in _typer_till_pong(k), "mikrofonen slås på utan ljud"
    assert not any("klipp" in rad.lower() for rad in logg)


def test_anteckningens_ljud_kommer_efter_beskedet(miljo, klockcert, mappar):
    _, sv, port, _ = miljo
    _ljud(sv, mappar / "ljud", antecknat=b"antecknat")
    sv.nav.hk.hor = "Köp kaffe"
    k = _klocka(port, klockcert, MED_KLIPP)
    k.prata(30, lage=bytes([diktering.ANTECKNA]))
    k.skicka(srv.STOPP)
    typer = []
    while srv.KLIPP not in typer:
        typer.append(k.las()[0])
    assert srv.RESULTAT in typer, "beskedet ska stå på klockan innan ljudet spelas"


def test_gammal_klocka_far_inga_klipp(miljo, klockcert, mappar):
    _, sv, port, _ = miljo
    _ljud(sv, mappar / "ljud", ansluten=b"hej", redo=b"redo", skickat=b"skickat")
    k = _klocka(port, klockcert)   # version 1.2 känner inte till klippen och skulle bryta kontakten
    nr, _ = _fraga(k)
    k.skicka(srv.HK_SKICKA, struct.pack(">H", nr))
    assert k.text(navet.SVAR)[0] == nr
    assert srv.KLIPP not in _typer_till_pong(k)


def test_utan_klipp_ar_klockan_tyst(miljo, klockcert, mappar):
    _, sv, port, _ = miljo
    _ljud(sv, mappar / "ljud")
    k = _klocka(port, klockcert, MED_KLIPP)
    k.skicka(srv.OPPNAT, bytes([diktering.HK]))
    assert srv.KLIPP not in _typer_till_pong(k)


def test_ljuden_ar_begransade(miljo, klockcert, mappar, monkeypatch):
    _, sv, port, _ = miljo
    _ljud(sv, mappar / "ljud", ansluten=b"hej", redo=b"redo")
    k = _klocka(port, klockcert, MED_KLIPP)
    assert _klipp(k) == b"hej"
    for lage in (diktering.HK, diktering.SKARMEN, diktering.HK, diktering.DIKTERA, diktering.ANTECKNA):
        k.skicka(srv.OPPNAT, bytes([lage]))
    assert _typer_till_pong(k).count(srv.KLIPP) == 1, "ett läge som väljs om och om igen svarar en gång"
    k2 = _klocka(port, klockcert, MED_KLIPP)
    assert srv.KLIPP not in _typer_till_pong(k2), "hälsningen kommer inte vid varje anslutning"
    monkeypatch.setattr(navet, "HALSA_SEK", 0)
    assert _klipp(_klocka(port, klockcert, MED_KLIPP)) == b"hej"
    k2.skicka(srv.OPPNAT, b"")
    assert stangd(k2), "fel längd bryter kontakten"


# ---- egna knappar

@pytest.fixture
def egna(miljo):
    """Skriver knappfilen som låtsasnavet läser. Filen tas bort efter testet."""
    fil = miljo[1].nav.knappar.fil

    def skriv(*poster):
        fil.write_text(json.dumps(list(poster), ensure_ascii=False), "utf-8")
    yield skriv
    fil.unlink(missing_ok=True)


def _knappnamn(k):
    data = k.nasta(srv.KNAPPAR)
    namn, i = [], 1
    for _ in range(data[0]):
        namn.append(data[i + 1:i + 1 + data[i]].decode())
        i += 1 + data[i]
    assert i == len(data)
    return namn


def _tryck(k, nr):
    k.skicka(srv.KNAPP, bytes([nr]))
    return k.resultat()


def test_egna_knappar_hela_vagen(miljo, klockcert, egna):
    dator, _, port, logg = miljo
    egna({"namn": "Skrivbord", "tangenter": "win+d"}, {"namn": "Nästa", "tangenter": "nästa"},
         {"namn": "Sida", "öppna": "https://example.com/a"})
    k = _klocka(port, klockcert, navet.MED_KNAPPAR)
    assert _knappnamn(k) == ["Skrivbord", "Nästa", "Sida"]
    assert _tryck(k, 0) == diktering.KNAPP_KLAR
    assert dator.handelser == [("ner", 0x5B), ("ner", 0x44), ("upp", 0x44), ("upp", 0x5B)]
    assert _tryck(k, 1) == diktering.KNAPP_KLAR and dator.handelser[-2:] == [("ner", 0xB0), ("upp", 0xB0)]
    assert _tryck(k, 2) == diktering.KNAPP_KLAR and dator.oppnade == [("https://example.com/a", ())]
    assert any("Knappen Skrivbord" in rad for rad in logg)


def test_knapp_nekas_nar_det_inte_gar(miljo, klockcert, egna):
    dator, _, port, logg = miljo
    egna({"namn": "Skrivbord", "tangenter": "win+d"}, {"namn": "Sida", "öppna": "https://example.com/a"})
    k = _klocka(port, klockcert, navet.MED_KNAPPAR)
    assert len(_knappnamn(k)) == 2
    dator.last = True
    assert _tryck(k, 0) == diktering.LAST
    dator.last, dator.stopp = False, diktering.UPPTAGEN   # en tangent hålls redan nere
    assert _tryck(k, 0) == diktering.UPPTAGEN
    dator.stopp = None
    assert _tryck(k, 2) == diktering.INGEN_KNAPP and _tryck(k, 255) == diktering.INGEN_KNAPP
    dator.oppnafel = OSError("finns inte")
    assert _tryck(k, 1) == diktering.KNAPP_FEL and any("gick inte att utföra" in rad for rad in logg)
    assert not dator.handelser and not dator.oppnade, "inget har tryckts eller öppnats"
    k.skicka(srv.KNAPP, b"")
    assert stangd(k), "fel längd bryter kontakten"


def test_andrad_knappfil_nar_klockan(miljo, klockcert, egna):
    dator, sv, port, _ = miljo
    egna({"namn": "Ett", "tangenter": "f13"})
    k = _klocka(port, klockcert, navet.MED_KNAPPAR)
    assert _knappnamn(k) == ["Ett"]
    sv.nav.visa_knappar(bara_andrade=True)
    assert srv.KNAPPAR not in _typer_till_pong(k), "samma knappar skickas inte igen"
    egna({"namn": "Två", "tangenter": "f14"}, {"namn": "Ett", "tangenter": "f13"})
    assert _tryck(k, 0) == diktering.INGEN_KNAPP, "klockan visade en annan knapp på den platsen"
    assert _knappnamn(k) == ["Två", "Ett"] and not dator.handelser
    assert _tryck(k, 0) == diktering.KNAPP_KLAR and dator.handelser == [("ner", 0x7D), ("upp", 0x7D)]
    egna()
    sv.nav.visa_knappar(bara_andrade=True)   # det vakten gör varje sekund
    assert _knappnamn(k) == []


def test_gammal_klocka_far_inga_knappar(miljo, klockcert, egna):
    egna({"namn": "Ett", "tangenter": "f13"})
    k = _klocka(miljo[2], klockcert, navet.MED_KLIPP)   # version 1.3 skulle bryta kontakten av ett okänt meddelande
    assert srv.KNAPPAR not in _typer_till_pong(k)
    miljo[1].nav.visa_knappar(bara_andrade=True)
    assert srv.KNAPPAR not in _typer_till_pong(k)


def test_knapp_utan_knappfil(miljo, klockcert):
    k = _klocka(miljo[2], klockcert, navet.MED_KNAPPAR)
    assert _knappnamn(k) == [] and _tryck(k, 0) == diktering.INGEN_KNAPP
