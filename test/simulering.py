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

import diktering  # noqa: E402
import identitet  # noqa: E402
import natverk  # noqa: E402
import win  # noqa: E402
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
        self.last, self.stopp, self.ljudfel = False, None, False
        self.tangenter = win.Kortkommando([0xA2, 0x5B], self._tangent)
        self.mick = LatsasMick()

    def _tangent(self, vk, upp):
        if self.last:
            raise win.WinFel("Windows tar inte emot tangenter på en låst skärm")
        self.handelser.append(("upp" if upp else "ner", vk))

    def hinder(self):
        return diktering.LAST if self.last else self.stopp

    def ljud(self):
        return LatsasLjud(self)

    def skarmen_last(self):
        return self.last


def main():
    port = int(sys.argv[1]) if len(sys.argv) > 1 else identitet.PORT
    dator = LatsasDator()

    def logg(text):
        print("%s | spelat %d byte | %s" % (text, len(dator.spelat), dator.handelser[-6:]), flush=True)

    server = Server(identitet.tls_server(), identitet.klocka_der(), identitet.soknyckel(),
                    diktering.Dikterare(dator, logg), logg, port)
    server.oppna(LOKALT)
    logg("Simuleringen lyssnar på 127.0.0.1:%d" % port)
    threading.Event().wait()


if __name__ == "__main__":
    main()
