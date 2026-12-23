"""En diktering i taget: håll Wisprs kortkommando, spela rösten i kabeln, släpp när allt är uppspelat."""
import queue
import threading
import time

import mikrofon
import skarmbild
import win

RUTA = 640                # 20 ms ljud
MAX_SEKUNDER = 120        # längsta diktering
TYST_SEKUNDER = 2.5       # så länge utan ljud = kontakten är borta
FORSPRANG = 0.35          # Wispr behöver öppna mikrofonen innan ljudet börjar
FORSPRANG_MAX = 1.0
EFTERSLAP = 0.4           # tystnad efter sista ordet innan kortkommandot släpps

# Vad klockan vill göra med talet
DIKTERA, SKARMEN, ANTECKNA, HK = range(4)

# Koder till klockan. De åtta första finns sedan version 1.0.
KLAR, LAST, INGEN_KABEL, INGEN_WISPR, UPPTAGEN, TIDSGRANS, TAPPAD, FEL = range(8)
FEL_MIKROFON, ANTECKNAT, SENARE, TYST, INGEN_HK, EJ_SPARAD, INGEN_BILD = range(8, 15)
KNAPP_KLAR, INGEN_KNAPP, KNAPP_FEL = range(15, 18)   # egna knappar, se knappar.py
TEXT = {KLAR: "klar", LAST: "datorns skärm är låst", INGEN_KABEL: "den virtuella ljudkabeln saknas",
        INGEN_WISPR: "Wispr Flow är inte igång", UPPTAGEN: "datorn är upptagen (en tangent hålls nere?)",
        TIDSGRANS: "tidsgränsen nådd", TAPPAD: "kontakten bröts", FEL: "ljud- eller tangentfel",
        FEL_MIKROFON: "Wispr lyssnar på en annan mikrofon än ljudkabeln, välj CABLE Output i Wispr"}


class Dator:
    """Det som dikteringen rör på datorn. Testerna byter ut den mot en simulering."""

    def __init__(self, genvagar, ljudsystem):
        self.genvagar = genvagar
        self.tangenter = win.Kortkommando(genvagar.koder["ptt"])
        self.mick = win.WisprMick()
        self.ljudsystem = ljudsystem

    def stang(self):
        self.tangenter.stang()

    def _folj_wispr(self):
        self.genvagar.las(genast=True)
        self.tangenter.byt(self.genvagar.koder["ptt"])

    def fel_mikrofon(self):
        return mikrofon.wispr_har_fel_mikrofon(self.ljudsystem.mikrofoner())

    def hinder(self):
        """Koden för det som stoppar en diktering just nu, eller None."""
        if win.skarmen_last():
            return LAST
        if not win.wispr_igang():
            return INGEN_WISPR
        if win.hitta_kabel() is None:
            return INGEN_KABEL
        if self.upptagen():
            return UPPTAGEN
        self._folj_wispr()
        return None

    def upptagen(self):
        """Sant när en tangent redan hålls nere, av en diktering eller av dig. Då skulle ett tryck bli ett annat."""
        return self.tangenter.nere or win.modifierare_nere()

    def ljud(self):
        kabel = win.hitta_kabel()
        if kabel is None:
            raise win.WinFel("den virtuella ljudkabeln saknas")
        return win.LjudUt(kabel[0])

    def skarmen_last(self):
        return win.skarmen_last()

    def skarmbild(self):
        return skarmbild.ta()


class Dikterare:
    """Delas av alla anslutningar, så att två dikteringar aldrig kan överlappa."""

    def __init__(self, dator, logg):
        self.dator, self.logg = dator, logg
        self._upptagen = threading.Lock()

    def upptagen(self):
        return self._upptagen.locked()

    def starta(self, svara):
        """Startar en diktering och returnerar den, eller en hinderkod."""
        if not self._upptagen.acquire(blocking=False):
            return UPPTAGEN
        try:
            hinder = self.dator.hinder()
            if hinder is None:
                d = Diktering(self, svara)
                d.start()
                return d
        except Exception:
            self._upptagen.release()
            raise
        self._upptagen.release()
        return hinder

    def avslutad(self):
        self._upptagen.release()


class Diktering(threading.Thread):
    def __init__(self, agare, svara):
        super().__init__(name="diktering", daemon=True)
        self.agare, self.dator, self.svara = agare, agare.dator, svara
        self.tangenter = self.dator.tangenter
        self.ko = queue.Queue(maxsize=400)  # 8 s; fylls den är något fel och dikteringen avbryts
        self.slut = threading.Event()
        self.orsak = KLAR
        self.mottaget = 0

    # ---- anropas av anslutningen
    def ljud_in(self, ruta):
        if self.slut.is_set():
            return
        self.mottaget += len(ruta)
        if self.mottaget > MAX_SEKUNDER * win.BYTE_PER_SEK:
            self.avsluta(TIDSGRANS)
            return
        try:
            self.ko.put_nowait(ruta)
        except queue.Full:
            self.avsluta(FEL)

    def avsluta(self, orsak=KLAR):
        if not self.slut.is_set():
            self.orsak = orsak
            self.slut.set()

    # ---- egen tråd
    def run(self):
        ljud = fel = None
        try:
            ljud = self.dator.ljud()
            ljud.oppna()
            self._kor(ljud)
        except Exception as e:  # tangenterna måste alltid släppas
            self.orsak, fel = FEL, e
        finally:
            self.slut.set()
            try:
                self.tangenter.slapp()
            finally:
                if ljud is not None:
                    ljud.stang()
                self._avsluta_och_svara()
        if fel:
            self.agare.logg("Fel under dikteringen: %s" % fel)
        self.agare.logg("Diktering på %.1f s: %s" % (self.mottaget / win.BYTE_PER_SEK, TEXT[self.orsak]))

    def _avsluta_och_svara(self):
        """Windows tar inte emot tangenter medan skärmen är låst. Då väntar nästa diktering tills de har släppts."""
        if not self.tangenter.nere:
            self.agare.avslutad()
            self.svara(self.orsak)
            return
        self.svara(self.orsak)
        self.agare.logg("Tangenterna släpps så snart skärmen är upplåst.")
        while self.tangenter.nere:
            time.sleep(0.2)
            self.tangenter.slapp()
        self.agare.avslutad()

    def _kor(self, ljud):
        _, _, fore = self.dator.mick.lage()
        t0 = time.monotonic()
        self.tangenter.tryck()
        self._vanta_pa_wispr(t0, fore)
        senast, last_koll = time.monotonic(), 0.0
        while True:
            nu = time.monotonic()
            if nu - last_koll > 0.25:
                last_koll = nu
                if self.dator.skarmen_last():
                    self.avsluta(LAST)
                    return  # kasta resten, inget ska skrivas på ett låst skrivbord
                if nu - t0 > MAX_SEKUNDER + 10:
                    self.avsluta(TIDSGRANS)
            try:
                ljud.spela(self.ko.get(timeout=0.02))
                senast = time.monotonic()
                continue
            except queue.Empty:
                pass
            if self.slut.is_set():
                break
            if time.monotonic() - senast > TYST_SEKUNDER:
                self.avsluta(TAPPAD)
                break
        grans = time.monotonic() + ljud.kvar() + 2.0
        while ljud.kvar() > 0 and time.monotonic() < grans and not self.dator.skarmen_last():
            time.sleep(0.02)
        time.sleep(EFTERSLAP)
        if self.orsak == KLAR and self.dator.fel_mikrofon():   # medan Wispr fortfarande lyssnar
            self.orsak = FEL_MIKROFON

    def _vanta_pa_wispr(self, t0, fore):
        """Låter Wispr öppna mikrofonen. Ljudet väntar i kön under tiden."""
        while True:
            gatt = time.monotonic() - t0
            kand, oppen, senast = self.dator.mick.lage()
            if gatt >= FORSPRANG_MAX or (gatt >= FORSPRANG and (not kand or oppen or senast != fore)):
                return
            time.sleep(0.015)
