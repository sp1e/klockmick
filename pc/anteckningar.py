"""Tankefångaren: en textfil per dag i ~/.klockmick/anteckningar. Fungerar också när datorn är låst.

Går talet inte att tolka just då sparas ljudet krypterat och tolkas senare, så att tanken inte försvinner.
"""
import datetime
import threading

import hk47
import identitet
import win

MAPP = identitet.MAPP / "anteckningar"
VANTAR = identitet.MAPP / "anteckningar-vantar"
MAX_VANTAR = 50


class Anteckningar:
    def __init__(self, tolk, logg):
        self.tolk, self.logg = tolk, logg
        self.las = threading.Lock()

    def spara(self, pcm, nar=None):
        """"skriven", "senare" eller "tyst"."""
        nar = nar or datetime.datetime.now()
        try:
            text = self.tolk.tolka(pcm)
        except hk47.HKFel as e:
            self.logg("Anteckningen sparades som ljud och skrivs ut senare: %s" % e)
            self._lagg_undan(pcm, nar)
            return "senare"
        if not text:
            return "tyst"
        self._skriv(text, nar)
        return "skriven"

    def _skriv(self, text, nar):
        with self.las:
            MAPP.mkdir(parents=True, exist_ok=True)
            fil = MAPP / ("%s.md" % nar.date().isoformat())
            ny = not fil.exists()
            with open(fil, "a", encoding="utf-8", newline="\n") as f:
                if ny:
                    f.write("# Anteckningar %s\n\n" % nar.date().isoformat())
                f.write("- **%s** %s\n" % (nar.strftime("%H:%M"), " ".join(text.split())))

    def _lagg_undan(self, pcm, nar):
        VANTAR.mkdir(parents=True, exist_ok=True)
        if len(list(VANTAR.glob("*.bin"))) >= MAX_VANTAR:
            raise OSError("för många anteckningar väntar på att skrivas ut")
        identitet.skriv(VANTAR / (nar.strftime("%Y%m%d-%H%M%S-%f") + ".bin"), win.skydda(pcm))

    def skriv_ut_vantande(self):
        """Tolkar ljud som sparades när tolken inte gick att nå. Returnerar hur många som blev klara."""
        klara = 0
        for fil in sorted(VANTAR.glob("*.bin")):
            nar = datetime.datetime.strptime(fil.stem, "%Y%m%d-%H%M%S-%f")
            try:
                text = self.tolk.tolka(win.las_upp(fil.read_bytes()))
            except hk47.HKFel:
                break   # tolken är fortfarande borta, försök nästa gång
            except (win.WinFel, OSError) as e:
                self.logg("Den sparade anteckningen %s gick inte att läsa: %s" % (fil.name, e))
                continue
            if text:
                self._skriv(text, nar)
            fil.unlink()
            klara += 1
        if klara:
            self.logg("%d sparade anteckningar är utskrivna" % klara)
        return klara
