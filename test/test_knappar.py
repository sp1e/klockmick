"""Prov av de egna knapparna när något går fel: filen, trycket och protokollet som klockan har sedan version 1.5."""
import json
import os
import pathlib

import pytest

from hjalp import vanta
from simulering import LatsasDator
from test_funktioner import _klocka, stangd

import diktering  # noqa: I100
import knappar
import nav as navet
import server as srv


def _skriv(fil, *poster):
    fil.write_text(json.dumps(list(poster), ensure_ascii=False), "utf-8")


# ---- filen

@pytest.mark.parametrize("mal", ["http://[fel", "https://[::1", "~annan\\x.exe"])
def test_en_felskriven_knapp_stoppar_inte_de_andra(tmp_path, monkeypatch, mal):
    monkeypatch.setenv("USERNAME", "okänd")   # då går ~annan inte att tolka
    fil = tmp_path / "knappar.json"
    _skriv(fil, {"namn": "Ett", "tangenter": "f13"}, {"namn": "Fel", "öppna": mal}, {"namn": "Två", "tangenter": "f14"})
    egna, fel = knappar.las(fil)
    assert [k.namn for k in egna] == ["Ett", "Två"] and len(fel) == 1 and fel[0].startswith("Knapp 2:")


def test_ett_tillfalligt_lasfel_tar_inte_bort_knapparna(tmp_path, monkeypatch):
    fil, logg, last = tmp_path / "knappar.json", [], []
    las = pathlib.Path.read_text

    def read_text(self, *a, **k):
        if last:
            raise PermissionError(13, "låst")
        return las(self, *a, **k)
    monkeypatch.setattr(pathlib.Path, "read_text", read_text)
    k = knappar.Knappar(fil, logg=logg.append)
    _skriv(fil, {"namn": "Ett", "tangenter": "f13"})
    assert k.namn() == ["Ett"]
    _skriv(fil, {"namn": "Ett", "tangenter": "f13"}, {"namn": "Två", "tangenter": "f14"})
    last.append(True)
    assert k.namn() == ["Ett"] and k.namn() == ["Ett"], "de gamla knapparna gäller tills filen går att läsa"
    assert len(logg) == 1 and "går inte att läsa" in logg[0]
    last.clear()
    assert k.namn() == ["Ett", "Två"]


def test_filen_lases_utan_att_leta_efter_det_som_ska_oppnas(tmp_path, monkeypatch):
    fil, sokta, stat = tmp_path / "knappar.json", [], os.stat
    _skriv(fil, {"namn": "Rapport", "öppna": "\\\\server\\delad\\rapport.xlsx"}, {"namn": "Program", "öppna": "finnsinte"},
           {"namn": "Arg", "öppna": "\\\\server\\delad\\app.exe", "argument": ["x"]},
           {"namn": "Skript", "öppna": "\\\\server\\delad\\app.cmd", "argument": ["x"]})
    with monkeypatch.context() as m:
        for modul, namn in ((os.path, "exists"), (os.path, "isfile"), (os.path, "isdir"), (os, "stat")):
            def leta(p, *a, _org=getattr(modul, namn), **k):
                if isinstance(p, int) or "server" not in str(p) and "finnsinte" not in str(p):
                    return _org(p, *a, **k)
                sokta.append(p)
                if _org is stat:
                    raise FileNotFoundError(p)
                return False
            m.setattr(modul, namn, leta)
        egna, fel = knappar.las(fil)
        assert [k.namn for k in egna] == ["Rapport", "Program", "Arg"] and len(fel) == 1 and "Knapp 4" in fel[0]
        assert not sokta, "en nätmapp som inte svarar skulle låsa klockans anslutning"
        with pytest.raises(knappar.Knappfel):
            knappar.oppna(egna[0].mal)
        assert sokta, "platsen kontrolleras vid trycket"
        egna, fel = knappar.kontrollera(fil)
    assert len(egna) == 3 and len(fel) == 4 and any("Rapport" in rad and "finns inte" in rad for rad in fel)


def test_kommandot_sager_till_nar_filen_ar_last(tmp_path, monkeypatch):
    def read_text(self, *a, **k):
        raise PermissionError(13, "låst")
    monkeypatch.setattr(pathlib.Path, "read_text", read_text)
    egna, fel = knappar.kontrollera(tmp_path / "knappar.json")
    assert egna == [] and len(fel) == 1 and "går inte att läsa" in fel[0]


@pytest.mark.parametrize("text", ["ctrl+alt+delete", "alt+ctrl+del", "ctrl+alt+shift+delete"])
def test_ctrl_alt_delete_nekas(text):
    with pytest.raises(knappar.Knappfel):
        knappar.tolka_tangenter(text)   # Windows släpper aldrig fram det från ett program
    assert knappar.tolka_tangenter("ctrl+delete") == [0xA2, 0x2E]


# ---- trycket

def test_hindret_kontrolleras_igen_nar_lightshot_har_startat(tmp_path):
    fil, d = tmp_path / "knappar.json", LatsasDator()
    _skriv(fil, {"namn": "Klipp", "tangenter": "lightshot"})

    def lightshot():
        d.last = True   # skärmen låstes medan Lightshot startade
        return [0xDC]
    try:
        k = knappar.Knappar(fil, d._tangent, d.oppna, lightshot=lightshot)
        knapp = k.knappar()[0]
        assert k.tryck(knapp, lambda: diktering.LAST if d.last else None) == diktering.LAST and not d.handelser
        k = knappar.Knappar(fil, d._tangent, d.oppna, lightshot=lambda: [0xDC])
        d.last = False
        assert k.tryck(knapp, lambda: None) is None and d.handelser == [("ner", 0xDC), ("upp", 0xDC)]
    finally:
        d.stang()


# ---- protokollet sedan 1.5

@pytest.fixture
def egna(miljo):
    fil = miljo[1].nav.knappar.fil
    yield lambda *poster: _skriv(fil, *poster)
    fil.unlink(missing_ok=True)


def _lista(k):
    """(listans nummer, namnen) i nästa knapplista."""
    data = k.nasta(srv.KNAPPAR)
    namn, i = [], 2
    for _ in range(data[1]):
        namn.append(data[i + 1:i + 1 + data[i]].decode())
        i += 1 + data[i]
    assert i == len(data)
    return data[0], namn


def _tryck(k, nr, lista, tryck):
    """Koden till trycket. Svaret bär tryckets nummer och är aldrig ett RESULTAT, som hör till dikteringen."""
    k.skicka(srv.KNAPP, bytes([nr, lista, tryck]))
    while True:
        typ, data = k.las(8)
        assert typ != srv.RESULTAT
        if typ == srv.KNAPPSVAR:
            assert data[0] == tryck and len(data) == 2
            return data[1]


def test_svaret_bar_tryckets_nummer(miljo, klockcert, egna):
    dator, _, port, _ = miljo
    egna({"namn": "Ett", "tangenter": "f13"})
    k = _klocka(port, klockcert, srv.MED_KNAPPSVAR)
    lista, namn = _lista(k)
    assert namn == ["Ett"]
    assert _tryck(k, 0, lista, 7) == diktering.KNAPP_KLAR and dator.handelser == [("ner", 0x7C), ("upp", 0x7C)]
    assert _tryck(k, 1, lista, 255) == diktering.INGEN_KNAPP


def test_ett_tryck_pa_den_gamla_listan_utfors_aldrig(miljo, klockcert, egna):
    dator, sv, port, _ = miljo
    egna({"namn": "Spela", "tangenter": "spela"}, {"namn": "Skrivbord", "tangenter": "win+d"})
    k = _klocka(port, klockcert, srv.MED_KNAPPSVAR)
    gammal, _ = _lista(k)
    egna({"namn": "Claude", "tangenter": "f13"}, {"namn": "Skrivbord", "tangenter": "win+d"})
    sv.nav.visa_knappar(bara_andrade=True)   # listan är på väg, och klockan visar fortfarande den gamla
    assert _tryck(k, 0, gammal, 1) == diktering.INGEN_KNAPP and not dator.handelser
    ny, namn = _lista(k)
    while namn != ["Claude", "Skrivbord"] or ny == gammal:
        ny, namn = _lista(k)
    sista = sv.aktiv.knapplista
    assert _tryck(k, 0, sista, 2) == diktering.KNAPP_KLAR and dator.handelser == [("ner", 0x7C), ("upp", 0x7C)]


def test_listans_nummer_gar_runt(miljo, klockcert, egna):
    egna({"namn": "Ett", "tangenter": "f13"})
    _, sv, port, _ = miljo
    k = _klocka(port, klockcert, srv.MED_KNAPPSVAR)
    _lista(k)
    sv.aktiv.knapplista = 255
    sv.nav.visa_knappar()
    lista, _ = _lista(k)
    assert lista == 0 and _tryck(k, 0, lista, 0) == diktering.KNAPP_KLAR


@pytest.mark.parametrize("version, data", [(srv.MED_KNAPPSVAR, b"\x00"), (navet.MED_KNAPPAR, b"\x00\x01\x01")])
def test_knappen_i_fel_form_bryter_kontakten(miljo, klockcert, egna, version, data):
    egna({"namn": "Ett", "tangenter": "f13"})
    k = _klocka(miljo[2], klockcert, version)
    k.skicka(srv.KNAPP, data)
    assert stangd(k) and not miljo[0].handelser


def test_skarmen_lases_medan_lightshot_startar(miljo, klockcert, egna):
    dator, sv, port, _ = miljo
    egna({"namn": "Klipp", "tangenter": "lightshot"})

    def lightshot():
        dator.last = True
        return [0xDC]
    sv.nav.knappar._lasta["lightshot"] = lightshot
    k = _klocka(port, klockcert, srv.MED_KNAPPSVAR)
    lista, _ = _lista(k)
    assert _tryck(k, 0, lista, 1) == diktering.LAST and not dator.handelser
    assert vanta(lambda: not sv.nav._knapplas.locked())
