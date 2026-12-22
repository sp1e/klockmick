"""Fasta ljud: korta klipp som klockan spelar vid bestämda tillfällen.

Klippen är dina egna filer (wav eller mp3) i ~/.klockmick/ljud/<tillfälle>/. Inget ljud följer med Klockmick, och
en tom mapp betyder att klockan är tyst vid det tillfället. Ligger flera klipp i en mapp väljs ett av dem.

    python klockmick.py ljud              hämta HK-47:s repliker ur din installation av Knights of the Old Republic
    python klockmick.py ljud <spelmapp>   samma sak, när spelet ligger någon annanstans än Steam lägger det
"""
import os
import random
from pathlib import Path

MAPP = Path.home() / ".klockmick" / "ljud"
MAX_KLIPP = 400000     # byte; fyra sekunder okomprimerat tal ryms med god marginal
SLUT = (".wav", ".mp3")

# Tillfällena. Namnet är mappens namn.
REDO, SKICKAT, SKARMEN, FEL, ANTECKNAT, ANSLUTEN, MIK_AV = (
    "redo", "skickat", "skarmen", "fel", "antecknat", "ansluten", "mik-av")
TILLFALLEN = {
    REDO: "HK-47 eller Fråga skärmen väljs på klockan",
    SKICKAT: "frågan har gått till HK-47",
    SKARMEN: "frågan har gått till HK-47 med en skärmbild",
    FEL: "HK-47 kunde inte svara",
    ANTECKNAT: "anteckningen är sparad",
    ANSLUTEN: "klockan har hittat datorn",
    MIK_AV: "datorns mikrofon stängs av från klockan",
}

# Spelets egna namn på HK-47:s repliker (streamsounds/P_hk47_<namn>.wav) och tillfället de passar.
KOTOR = {
    REDO: ("slct1", "slct2", "slct3"),     # Ready. / Master? / Acknowledgement.
    SKICKAT: ("block", "bat5"),            # Affirmative. / Engaging.
    SKARMEN: ("srch", "bat6"),             # All sensors set to maximum sensitivity. / Homing in on target.
    FEL: ("flock", "low"),                 # Unsuccessful attempt. / Warning! Excessive damage sustained!
    ANTECKNAT: ("slock",),                 # Successful entry.
    ANSLUTEN: ("rprty",),                  # Rejoining group.
    MIK_AV: ("stlh",),                     # Stealth mode active.
}
SPELMAPPAR = (
    Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Steam/steamapps/common/swkotor",
    Path(r"C:\GOG Games\Star Wars - KotOR"),
)


class Klipp:
    """Väljer klippet till ett tillfälle. Mappen läses varje gång, så nya filer gäller utan omstart."""

    def __init__(self, mapp=None, valj=random.choice):
        self.mapp, self._valj, self._senast = mapp or MAPP, valj, {}

    def filer(self, tillfalle):
        mapp = self.mapp / tillfalle
        if tillfalle not in TILLFALLEN or not mapp.is_dir():
            return []
        return sorted(f for f in mapp.iterdir()
                      if f.suffix.lower() in SLUT and f.is_file() and 0 < f.stat().st_size <= MAX_KLIPP)

    def valj(self, tillfalle):
        """Klippet som byte, eller None när mappen är tom. Samma klipp kommer inte två gånger i rad."""
        filer = self.filer(tillfalle)
        if not filer:
            return None
        andra = [f for f in filer if f != self._senast.get(tillfalle)]
        vald = self._valj(andra or filer)
        self._senast[tillfalle] = vald
        return vald.read_bytes()

    def antal(self):
        return {t: len(self.filer(t)) for t in TILLFALLEN}


class Spelfel(Exception):
    """Spelet eller en replik gick inte att hitta. Texten går att visa."""


def hitta_spelet(angiven=None):
    for mapp in ([Path(angiven)] if angiven else SPELMAPPAR):
        if (mapp / "streamsounds").is_dir():
            return mapp
    if angiven:
        raise Spelfel("Mappen %s har ingen undermapp streamsounds. Ange mappen där swkotor.exe ligger." % angiven)
    raise Spelfel("Hittade inte Knights of the Old Republic. Ange spelmappen: python klockmick.py ljud <spelmapp>")


def _las_replik(fil):
    """Spelets ljudfiler har ett skal före det riktiga ljudet. Här tas skalet bort, ljudet ändras inte."""
    data = fil.read_bytes()
    start = data.find(b"RIFF", 0, 4096)
    if start < 0 or data[start + 8:start + 12] != b"WAVE":
        raise Spelfel("%s är inte en ljudfil i spelets format." % fil.name)
    return data[start:]


def hamta_kotor(spelmapp=None, mal=None):
    """Kopierar HK-47:s repliker till mapparna för fasta ljud. Returnerar antalet kopierade och de som saknades."""
    spel, mal = hitta_spelet(spelmapp), mal or MAPP
    finns = {f.name.lower(): f for f in (spel / "streamsounds").iterdir()}
    kopierade, saknas = 0, []
    for tillfalle, namn in KOTOR.items():
        for n in namn:
            fil = finns.get("p_hk47_%s.wav" % n)
            if fil is None:
                saknas.append(n)
                continue
            ut = mal / tillfalle / ("hk47-%s.wav" % n)
            ut.parent.mkdir(parents=True, exist_ok=True)
            ut.write_bytes(_las_replik(fil))
            kopierade += 1
    return kopierade, saknas


def kor(spelmapp=None):
    """Kommandot ljud. Returnerar felkoden."""
    try:
        kopierade, saknas = hamta_kotor(spelmapp)
    except (Spelfel, OSError) as e:
        print("Replikerna gick inte att hämta: %s" % e)
        return 1
    print("%d repliker ligger nu i %s" % (kopierade, MAPP))
    if saknas:
        print("Saknades i spelet: %s" % ", ".join(saknas))
    for tillfalle, n in Klipp().antal().items():
        print("  %-10s %d klipp  (%s)" % (tillfalle, n, TILLFALLEN[tillfalle]))
    print("Flytta eller ta bort filer i mapparna för att ändra. Mottagaren behöver inte startas om.")
    return 1 if saknas else 0
