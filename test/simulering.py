"""En låtsasdator för testerna: inga riktiga tangenttryck, inget ljud och ingen kontakt med Wispr.

Körd direkt startar den en mottagare på 127.0.0.1 för prov mot emulatorn. Varje diktering skrivs ut som en rad.
"""
import os
import sys
import threading
import time
from pathlib import Path

if __name__ == "__main__" and not os.environ.get("KLOCKMICK_MAPP"):
    sys.exit("Sätt KLOCKMICK_MAPP till en testmapp först, så att den riktiga parkopplingen inte rörs.")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pc"))

import anteckningar  # noqa: E402
import diktering  # noqa: E402
import hk47  # noqa: E402
import identitet  # noqa: E402
import knappar  # noqa: E402
import mikrofon  # noqa: E402
import natverk  # noqa: E402
import win  # noqa: E402
from nav import Nav  # noqa: E402
from server import Server  # noqa: E402

LOKALT = natverk.Nat("127.0.0.1", 8, "test")


class LatsasLjud:
    """Spelar i realtid, som en riktig ljudenhet, men sparar bara ljudet."""

    def __init__(self, dator):
        self.dator, self.klar_vid = dator, 0.0

    def oppna(self):
        if self.dator.ljudfel:
            raise win.WinFel("låtsasfel")
        self.dator.handelser.append("ljud öppet")

    def spela(self, pcm):
        self.dator.spelat += pcm
        self.klar_vid = max(self.klar_vid, time.monotonic()) + len(pcm) / win.BYTE_PER_SEK

    def kvar(self):
        return max(0.0, self.klar_vid - time.monotonic())

    def stang(self):
        self.dator.handelser.append("ljud stängt")


class LatsasMick:
    def lage(self):
        return False, False, 0


class LatsasDator:
    def __init__(self):
        self.handelser, self.spelat = [], bytearray()
        self.last, self.stopp, self.ljudfel, self.felmick = False, None, False, False
        self.tangenter = win.Kortkommando([0xA2, 0x5B], self._tangent)
        self.bilder, self.bildfel = 0, None
        self.oppnade, self.oppnafel = [], None   # det de egna knapparna har öppnat
        self.oppna_program, self.framme = set(), []   # program med ett fönster, och de som har tagits fram
        self.mick = LatsasMick()

    def nere(self):
        return self.tangenter.nere

    def skarmbild(self):
        if self.bildfel:
            raise self.bildfel
        self.bilder += 1
        return b"bild %d" % self.bilder

    def fel_mikrofon(self):
        return self.felmick

    def _tangent(self, vk, upp):
        if self.last:
            raise win.WinFel("Windows tar inte emot tangenter på en låst skärm")
        self.handelser.append(("upp" if upp else "ner", vk))

    def hinder(self):
        return diktering.LAST if self.last else self.stopp

    def upptagen(self):
        return self.tangenter.nere or self.stopp == diktering.UPPTAGEN

    def oppna(self, mal, argument=()):
        if self.oppnafel:
            raise self.oppnafel
        self.oppnade.append((mal, tuple(argument)))

    def vaxla(self, exe):
        if exe not in self.oppna_program:
            return False
        self.framme.append(exe)
        return True

    def ljud(self):
        return LatsasLjud(self)

    def skarmen_last(self):
        return self.last

    def stang(self):
        self.tangenter.stang()


class LatsasMikrofoner:
    """Två riktiga mikrofoner och kabeln, utan att röra Windows."""

    def __init__(self):
        self.enheter = {"inbyggd": ["Inbyggd mikrofon", False, set()], "headset": ["Headset", False, set()],
                        "kabel": ["CABLE Output (VB-Audio Virtual Cable)", False, set()]}

    def mikrofoner(self):
        return [mikrofon.Mikrofon(i, n, av, frozenset(lyss)) for i, (n, av, lyss) in self.enheter.items()]

    def satt(self, ident, avstangd):
        if ident in self.enheter:
            self.enheter[ident][1] = avstangd
        return ident in self.enheter


class LatsasHK:
    """HK-47 utan att starta någon Claude: hör alltid samma sak och svarar med en mening."""
    port = hk47.STANDARDPORT

    def __init__(self):
        self.pa, self.hor, self.fragor, self.svaret, self.paus = True, "Hur går det?", [], "Utmärkt, Mästare.", 0.0
        self.skickade_bilder = []
        self.mp3, self.inlasta = b"\xff\xf3" + bytes(40000), 0

    def igang(self):
        return self.pa

    def _kolla(self):
        if not self.pa:
            raise hk47.HKFel("HK-47 är inte igång")

    def tolka(self, pcm):
        self._kolla()
        return self.hor

    def fraga(self, text, bild=None):
        self._kolla()
        self.fragor.append(text)
        self.skickade_bilder.append(bild)
        return "c-1"

    def svar(self, mid, avbryt):
        time.sleep(self.paus)
        return None if avbryt() else self.svaret

    def delar(self, text):
        return [text]

    def tal(self, text):
        self._kolla()
        self.inlasta += 1
        return self.mp3


def latsasnav(dator, logg):
    """Ett nav där inget når den riktiga datorn: de egna knapparna trycker och öppnar bara i låtsasdatorn."""
    hk = LatsasHK()
    egna = knappar.Knappar(identitet.MAPP / "knappar.json", dator._tangent, dator.oppna, logg,
                            vaxla=dator.vaxla, lightshot=lambda: [0xDC],
                            notetaker=lambda: [0x5B, 0xA4, 0x4D])
    return Nav(diktering.Dikterare(dator, logg), mikrofon.Knapp(LatsasMikrofoner(), logg), hk,
               anteckningar.Anteckningar(hk, logg), logg, knappar=egna)


def main():
    port = int(sys.argv[1]) if len(sys.argv) > 1 else identitet.PORT
    dator = LatsasDator()

    def logg(text):
        print("%s | spelat %d byte | %s" % (text, len(dator.spelat), dator.handelser[-6:]), flush=True)

    nav = latsasnav(dator, logg)
    nav.hk.paus = 3.0
    nav.hk.mp3 = Path(sys.argv[2]).read_bytes() if len(sys.argv) > 2 else nav.hk.mp3
    server = Server(identitet.tls_server(), identitet.klocka_der(), identitet.soknyckel(),
                    nav, logg, port)
    server.oppna(LOKALT)
    threading.Thread(target=nav.vakta, args=(threading.Event(),), daemon=True).start()
    logg("Simuleringen lyssnar på 127.0.0.1:%d" % port)
    threading.Event().wait()


if __name__ == "__main__":
    main()
