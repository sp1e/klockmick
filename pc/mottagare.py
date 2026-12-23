"""Mottagaren: håller ihop servern, dikteringen, mikrofonen och ikonen från start till avslut."""
import atexit
import errno
import os
import queue
import ssl
import sys
import threading
import time

import anteckningar
import autostart
import diktering
import genomslapp
import hk47
import identitet
import ikon
import installningar
import klipp
import knappar
import mikrofon
import natverk
import win
from nav import Nav, oppna_anteckningar
from server import Server

LOGG = identitet.MAPP / "logg.txt"
MAX_LOGG = 500_000
_rader = queue.SimpleQueue()


def logg(text):
    """Köar raden. Markerad text i ett konsolfönster stoppar utskrifter, och det får inte stoppa en diktering."""
    _rader.put(time.strftime("%Y-%m-%d %H:%M:%S ") + text)


def _skriv_rader(till_fil):
    while True:
        rad = _rader.get()
        if not till_fil:
            print(rad, flush=True)
            continue
        try:
            if LOGG.exists() and LOGG.stat().st_size > MAX_LOGG:
                os.replace(LOGG, LOGG.with_name("logg-gammal.txt"))
            with open(LOGG, "a", encoding="utf-8") as f:
                f.write(rad + "\n")
        except OSError:
            time.sleep(1)   # loggfilen är låst av ett annat program; mottagaren ska fungera ändå


def valj_nat():
    """Det första godkända nätet datorn är på, eller None."""
    godkanda = identitet.godkanda_nat()
    return next((n for n in natverk.aktuella_nat() if n.avtryck in godkanda), None)


def hk():
    return hk47.HK47(installningar.las()["hk47_port"])


class Mottagare:
    def __init__(self):
        """ValueError om Wisprs kortkommando inte kan användas."""
        win.Kortkommando(win.wispr_kortkommando())
        self.ljud, genvagar = mikrofon.Ljudsystem(), win.Genvagar(logg)
        self.dator = diktering.Dator(genvagar, self.ljud)
        self.dikterare = diktering.Dikterare(self.dator, logg)
        self.knapp = mikrofon.Knapp(self.ljud, logg)
        self.hk = hk()
        self.nav = Nav(self.dikterare, self.knapp, self.hk, anteckningar.Anteckningar(self.hk, logg), logg, klipp.Klipp(),
                       knappar.Knappar(logg=logg))
        self.genomslapp = genomslapp.Genomslapp(genomslapp.Dator(genvagar, self.ljud), self.dikterare, logg)
        self.slut, self.paus = threading.Event(), threading.Event()
        self.server, self.fel = None, ""
        self._stangd, self._klar = threading.Lock(), threading.Event()

    def starta(self):
        atexit.register(self.stang)
        self._aterstall_mikrofonen()   # efter en krasch
        if not installningar.las()["bada_mikrofonerna"]:
            self.genomslapp.pa.clear()
        self.genomslapp.start()
        threading.Thread(target=self.nav.vakta, args=(self.slut,), name="vakt", daemon=True).start()
        kabel = win.hitta_kabel()
        logg("Klockmick är igång. Wisprs kortkommando: %s" % win.kortkommando_text(self.dator.tangenter.koder))
        logg("Välj den här mikrofonen i Wispr: %s" % kabel[2] if kabel else
             "Ingen virtuell ljudkabel hittades. Installera VB-CABLE först.")

    def _aterstall_mikrofonen(self):
        try:
            self.knapp.aterstall()
        except OSError as e:
            logg("Mikrofonen gick inte att slå på igen: %s" % e)

    def stang(self):
        """Släpper tangenter, mikrofon och port. Får anropas flera gånger och från olika trådar."""
        if not self._stangd.acquire(blocking=False):
            self._klar.wait(4)   # programmet får inte avslutas medan en annan tråd återställer datorn
            return
        try:
            self.dator.stang()
        finally:
            self.slut.set()
            self.genomslapp.stoppa()
            self._aterstall_mikrofonen()
            if self.server:
                self.server.stang()
            self._klar.set()

    def kor(self):
        """Tar emot klockan tills mottagaren avslutas. Läser in nycklarna igen när parkopplingen ändras."""
        while not self.slut.is_set():
            if identitet.stampel() is None:
                self.fel = "Ingen klocka är parkopplad"
                self.slut.wait(2)
                continue
            try:
                self.fel = ""
                self._ta_emot()
                if not self.slut.is_set():
                    logg("Parkopplingen har ändrats. Den gamla klockan gäller inte längre.")
            except Exception as e:   # utan fönster får felet inte försvinna med tråden
                self.fel = "Mottagaren stannade: %s" % e
                logg("%s (%s). Nytt försök om 30 sekunder." % (self.fel, type(e).__name__))
                self.slut.wait(30)

    def _ta_emot(self):
        stampel = identitet.stampel()
        try:
            self.server = Server(identitet.tls_server(), identitet.klocka_der(), identitet.soknyckel(), self.nav, logg,
                                 identitet.PORT)
        except (identitet.EjParkopplad, FileNotFoundError, ssl.SSLError):
            if stampel and identitet.stampel() == stampel:
                raise  # nycklarna är trasiga, inte på väg att bytas
            return
        try:
            self._vakta_natet(self.server, stampel)
        finally:
            self.server.stang()

    def _vakta_natet(self, server, stampel):
        """Håller porten öppen bara på ett godkänt nät. Återvänder när parkopplingen har ändrats."""
        missar, forra = 0, "start"
        while not self.slut.is_set() and identitet.stampel() == stampel:
            paus = self.paus.is_set()
            nat = None if paus else valj_nat()
            if nat is None and server.nat is not None and missar < 1 and not paus:
                missar += 1  # routern kan missa ett enstaka svar
            elif nat != server.nat or forra in ("start", "fel"):
                missar, forra = 0, self._byt_nat(server, nat, forra)
            else:
                missar = 0
            for _ in range(10):
                if self.slut.wait(0.5) or self.paus.is_set() != paus:
                    break

    def _byt_nat(self, server, nat, forra):
        if nat is None:
            self.fel = ""
            server.stang()
            if forra is not None and not self.paus.is_set():
                logg("Datorn är inte på ett godkänt nät. Porten är stängd.")
                logg("Är du hemma? Kör: python klockmick.py nät")
            return None
        try:
            server.oppna(nat)
            self.fel = ""
            logg("Lyssnar på %s, port %d. Håll in knappen på klockan och prata." % (nat.ip, server.port))
        except OSError as e:
            fel = ("Porten är upptagen. Stäng den andra Klockmick, så tar den här över" if e.errno == errno.EADDRINUSE
                   else "Porten gick inte att öppna")
            if fel != self.fel:   # nytt försök görs var femte sekund, men loggen behöver bara felet en gång
                self.fel = fel
                logg("%s (%s)" % (fel, e))
            return "fel"
        return nat


def valj_autostart(pa):
    autostart.satt(pa)
    installningar.satt(autostart_vald=True)


def _forsta_autostarten():
    """Första gången i bakgrunden slås autostarten på. Sedan gäller det du väljer i menyn."""
    if installningar.las()["autostart_vald"]:
        return
    try:
        valj_autostart(True)
        logg("Klockmick startar med Windows från och med nu. Det går att ändra i menyn.")
    except OSError as e:
        logg("Autostarten gick inte att slå på: %s" % e)


class Meny:
    """Det ikonen visar och det som går att välja när man klickar på den."""

    def __init__(self, mottagare, kontroll):
        self.m, self.kontroll = mottagare, kontroll
        self.ikon = None

    def lage(self):
        m = self.m
        if m.knapp.av:
            return ikon.TYST, True, "Klockmick: mikrofonen är avstängd"
        if m.fel:
            return ikon.FEL, False, "Klockmick: " + m.fel
        if m.paus.is_set():
            return ikon.VANTAR, True, "Klockmick är pausad"
        if m.nav.anslutning is not None:
            return ikon.ANSLUTEN, False, "Klockmick: klockan är ansluten"
        if m.server is None or m.server.nat is None:
            return ikon.VANTAR, False, "Klockmick: datorn är inte på ett godkänt nät"
        return ikon.VANTAR, False, "Klockmick väntar på klockan"

    def rader(self):
        m, jobb = self.m, 4747
        port = m.hk.port
        return [
            (self.lage()[2].removeprefix("Klockmick: "), False, None), (None, False, None),
            ("Mikrofonen är på", m.nav.hors(), self._byt_mikrofon),
            ("Släpp fram datorns mikrofon till Wispr", m.genomslapp.pa.is_set(), self._byt_genomslapp),
            (None, False, None),
            ("HK-47 på port 4748 (privat)", port == hk47.STANDARDPORT, lambda: self._byt_hk(hk47.STANDARDPORT)),
            ("HK-47 på port %d (jobb)" % jobb, port == jobb, lambda: self._byt_hk(jobb)), (None, False, None),
            ("Öppna anteckningarna", False, oppna_anteckningar), ("Öppna loggen", False, lambda: os.startfile(LOGG)),
            ("Ändra klockans knappar", False, knappar.oppna_filen),
            ("Kontrollera att allt är på plats", False, self._kontrollera), (None, False, None),
            ("Starta med Windows", autostart.pa(), lambda: valj_autostart(not autostart.pa())),
            ("Pausa", m.paus.is_set(), lambda: m.paus.clear() if m.paus.is_set() else m.paus.set()),
            ("Avsluta", False, lambda: self.ikon.stang()),
        ]

    def _byt_mikrofon(self):
        self.m.nav.mikrofonen(not self.m.nav.hors())

    def _byt_genomslapp(self):
        pa = not self.m.genomslapp.pa.is_set()
        self.m.genomslapp.pa.set() if pa else self.m.genomslapp.pa.clear()
        installningar.satt(bada_mikrofonerna=pa)

    def _byt_hk(self, port):
        self.m.hk.port = port
        installningar.satt(hk47_port=port)

    def _kontrollera(self):
        threading.Thread(target=lambda: ikon.meddela("\n".join(self.kontroll()[1]), "Klockmick kontroll"),
                         daemon=True).start()


def _ny_mottagare():
    if not win.ensam():
        raise RuntimeError("Klockmick är redan igång. Titta efter mikrofonen vid klockan i aktivitetsfältet.")
    try:
        return Mottagare()
    except ValueError as e:
        raise RuntimeError("Wisprs kortkommando kan inte användas: %s." % e) from None


def i_fonstret():
    try:
        m = _ny_mottagare()
    except RuntimeError as e:
        sys.exit(str(e))
    if identitet.stampel() is None:
        sys.exit("Ingen klocka är parkopplad. Kör: python klockmick.py installera")
    threading.Thread(target=_skriv_rader, args=(False,), name="logg", daemon=True).start()
    win.vid_avslut(m.stang)
    m.starta()
    try:
        m.kor()
    except KeyboardInterrupt:
        pass
    finally:
        m.stang()


def i_bakgrunden(kontroll):
    """Utan fönster: ikonen i huvudtråden, mottagaren i en egen tråd och loggen i en fil."""
    identitet.MAPP.mkdir(parents=True, exist_ok=True)
    threading.Thread(target=_skriv_rader, args=(True,), name="logg", daemon=True).start()
    try:
        m = _ny_mottagare()
    except RuntimeError as e:
        ikon.meddela(str(e))
        sys.exit(1)
    try:
        meny = Meny(m, kontroll)
        meny.ikon = ikon.Ikon(meny.lage, meny.rader, m.stang)
        m.starta()
        _forsta_autostarten()
        threading.Thread(target=m.kor, name="mottagare", daemon=True).start()
        meny.ikon.kor()
    except Exception as e:
        logg("Klockmick avslutades av ett fel: %s: %s" % (type(e).__name__, e))
        m.stang()   # mikrofonen och tangenterna ska inte vänta på att rutan stängs
        ikon.meddela("Klockmick avslutades av ett fel. Starta det igen med Starta Klockmick.cmd.\n\n%s: %s"
                     % (type(e).__name__, e))
        raise
    finally:
        m.stang()
        logg("Klockmick är avslutat")
        time.sleep(0.3)   # loggens sista rad skrivs i en egen tråd
