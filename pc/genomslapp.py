"""Båda mikrofonerna: Wispr står alltid på ljudkabeln, och datorns mikrofon släpps in i den när du använder tangentbordet.

Datorns mikrofon öppnas först när Wisprs kortkommando trycks ned eller när Wispr börjar lyssna, och stängs när Wispr
slutar. Ljudet går bara in i kabeln.
"""
import threading
import time

import win

RUTA = 320              # 10 ms, så att fördröjningen blir kort
TAKT = 0.02             # så ofta läses tangenterna
WISPR_VARV = 5          # och vart femte varv om Wispr lyssnar, för det kostar mer
INGEN_START = 1.2       # Wispr började aldrig lyssna: stäng mikrofonen igen
EFTER_SLAPP = 0.6       # Wispr kan lyssna en kort stund efter att tangenterna släppts
LYSSNAR_VIDARE = 3.0    # lyssnar Wispr längre än så utan nedtryckta tangenter är det Notetaker i ett möte


class Dator:
    """Det som genomsläppet rör på datorn. Testerna byter ut den mot en simulering."""

    def __init__(self, genvagar, ljudsystem):
        self.genvagar, self.ljudsystem = genvagar, ljudsystem
        self.mick = win.WisprMick()

    def nedtryckt(self):
        self.genvagar.las()
        return win.nedtryckta(self.genvagar.koder["ptt"])

    def wispr_lyssnar(self):
        return self.mick.lage()[1]

    def oppna(self):
        """(inspelning, uppspelning), eller None när det inte finns något att koppla ihop."""
        kabel = win.hitta_kabel()
        if kabel is None or self._kabeln_ar_vald():
            return None
        ut = win.LjudUt(kabel[0])
        ut.oppna()
        try:
            in_ = win.LjudIn(RUTA)
            in_.oppna()
        except win.WinFel:
            ut.stang()
            raise
        return in_, ut

    def _kabeln_ar_vald(self):
        """Är kabeln Windows valda mikrofon skulle ljudet gå runt i en ring."""
        namn = self.ljudsystem.standard().lower()
        return not namn or "cable" in namn or "vb-audio" in namn


class Genomslapp(threading.Thread):
    def __init__(self, dator, dikterare, logg):
        super().__init__(name="genomslapp", daemon=True)
        self.dator, self.dikterare, self.logg = dator, dikterare, logg
        self.pa, self.slut = threading.Event(), threading.Event()
        self.pa.set()
        self._fel_logg = 0.0

    def stoppa(self):
        self.slut.set()

    def run(self):
        klockan, varv = False, 0
        while not self.slut.wait(TAKT):
            varv += 1
            if not self.pa.is_set() or self.dikterare.upptagen():
                klockan = True
                continue
            try:
                if klockan:   # Wispr lyssnar en stund till efter en diktering från klockan, och den ska förbli ren
                    self._vanta_ut()
                    klockan = False
                elif self.dator.nedtryckt() or varv % WISPR_VARV == 0 and self.dator.wispr_lyssnar():
                    self._koppla()
            except (win.WinFel, OSError) as e:
                self._logga_fel(e)
                self._vanta_ut()

    def _ska_fortsatta(self):
        return self.pa.is_set() and not self.slut.is_set() and not self.dikterare.upptagen()

    def _koppla(self):
        t0 = time.monotonic()
        par = self.dator.oppna()
        if par is None:
            self._vanta_ut()
            return
        in_, ut = par
        oppet, antal = time.monotonic() - t0, 0
        try:
            antal = self._mata(in_, ut, t0)
        finally:
            in_.stang()
            ut.stang()
        self._vanta_ut()   # mikrofonen är stängd; samma tryck ska inte öppna den igen
        if antal * RUTA > win.BYTE_PER_SEK // 2:
            self.logg("Datorns mikrofon användes i %.1f s (öppen efter %d ms)"
                      % (antal * RUTA / win.BYTE_PER_SEK, oppet * 1000))

    def _mata(self, in_, ut, t0):
        hord, sist, koll, antal = False, t0, 0.0, 0
        while self._ska_fortsatta():
            nu = time.monotonic()
            if nu - koll > 0.05:
                koll = nu
                nere, lyssnar = self.dator.nedtryckt(), self.dator.wispr_lyssnar()
                hord = hord or lyssnar
                if nere or lyssnar:
                    sist = nu
                if not hord and nu - t0 > INGEN_START or nu - sist > EFTER_SLAPP:
                    break
            ruta = in_.las()
            if ruta is None:
                time.sleep(0.003)
            elif ut.kvar() < 0.1:   # hellre ett litet hopp än en fördröjning som växer
                ut.spela(ruta)
                antal += 1
        return antal

    def _vanta_ut(self):
        """Väntar tills tangenterna är uppe och Wispr tyst, så att samma tryck inte startar om kopplingen.

        I ett möte tystnar Wispr inte. Då släpps datorns mikrofon fram igen efter en kort stund.
        """
        uppe = time.monotonic()
        while self._ska_fortsatta():
            if self.dator.nedtryckt():
                uppe = time.monotonic()
            elif not self.dator.wispr_lyssnar() or time.monotonic() - uppe > LYSSNAR_VIDARE:
                return
            time.sleep(0.05)

    def _logga_fel(self, e):
        nu = time.monotonic()
        if nu - self._fel_logg > 30:
            self._fel_logg = nu
            self.logg("Datorns mikrofon kunde inte släppas fram: %s" % e)
