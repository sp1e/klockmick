"""Knyter ihop klockans knappar med det som finns på datorn. Servern sköter nätet, det här sköter innehållet."""
import os
import struct
import threading
import time

import diktering
import hk47
import klipp
import uppdatering
import win

# Lägesbitar till klockan
LAST, MIK_FINNS, MIK_HORS, HK_IGANG = 1, 2, 4, 8

# Vad en HK-47-text är
TOM, HORDE, VANTAR, SVAR, HK_FEL, HORDE_BILD = range(6)   # HORDE_BILD: en skärmbild följer med frågan
MED_SKARMBILD = 3       # den första klockappen som säger att skärmbilden följer med
MED_KLIPP = 4           # den första klockappen som spelar fasta ljud
MED_KNAPPAR = 5         # den första klockappen som visar egna knappar
KNAPP_SEK = 0.1         # tätare än så trycks inga knappar, hur klockan än beter sig
HALSA_SEK = 600         # så ofta får klockan höra att den har hittat datorn
OPPNAT_SEK = 2.0        # tätare än så svarar datorn inte med ljud när ett läge väljs
MAX_TEXT = 12000        # byte, det klockan visar
MAX_UPPLAST = 1200      # tecken som HK-47 läser upp
GAMMAL = 1800           # sekunder som ett svar ligger kvar åt klockan
MAX_TOLKNINGAR = 3      # samtidigt; en klocka som beter sig fel ska inte kunna starta hur många som helst


class Inspelning:
    """Talet till en anteckning eller till HK-47. Ligger bara i minnet och lämnas över när knappen släpps."""

    def __init__(self, klar):
        self.klar, self.pcm, self.slut = klar, bytearray(), False

    def ljud_in(self, ruta):
        if len(self.pcm) < diktering.MAX_SEKUNDER * win.BYTE_PER_SEK:
            self.pcm += ruta

    def avsluta(self, orsak=diktering.KLAR):
        if not self.slut:
            self.slut = True
            threading.Thread(target=self.klar, args=(bytes(self.pcm), orsak), name="inspelning", daemon=True).start()


class Samtal:
    """Ett ärende i taget med HK-47: det han hörde, din bekräftelse, svaret och rösten."""

    def __init__(self, hk, logg, lat=lambda tillfalle: None):
        self.hk, self.logg, self.lat = hk, logg, lat
        self.las = threading.Lock()
        self.nr, self.slag, self.text, self.tid = 0, TOM, "", 0.0
        self.bild = None   # skärmbilden till en fråga som väntar på ditt ja, bara i minnet
        self.till = None   # klockans anslutning just nu
        self.rost, self.talar = [], False   # delarna av svaret som redan är inlästa
        self.tala_sedan = 0   # numret på ett svar som klockan bad om medan ett annat lästes in

    def koppla(self, anslutning):
        """En klocka har anslutit. Den får det som hände medan den var borta."""
        with self.las:
            self.till = anslutning
            self._glom_gammalt()
            self._visa()

    def koppla_ifran(self, anslutning):
        with self.las:
            if self.till is anslutning:
                self.till = None

    def _glom_gammalt(self):
        if self.slag != TOM and time.monotonic() - self.tid > GAMMAL:
            self.slag, self.text, self.bild = TOM, "", None

    def stada(self):
        """En skärmbild ska inte ligga kvar i minnet när klockan aldrig kommer tillbaka."""
        with self.las:
            if self.till is None:
                self._glom_gammalt()

    def _visa(self):
        if self.till is not None:
            data = self.text.encode()[:MAX_TEXT].decode(errors="ignore").encode()
            self.till.skicka_text(self.nr, HORDE_BILD if self.bild else self.slag, data)

    def _byt(self, slag, text="", nr=None, bild=None):
        """Nytt läge. Är nr angivet gäller det bara om ärendet fortfarande är detsamma."""
        with self.las:
            if nr is not None and nr != self.nr:
                return False
            self.slag, self.text, self.tid, self.bild = slag, text, time.monotonic(), bild
            self._visa()
            return True

    def hort(self, pcm, bild=None):
        """Tolkar talet och frågar klockan om det blev rätt. Svarar med koden till klockan."""
        try:
            text = self.hk.tolka(pcm)
        except hk47.HKFel as e:
            self.logg("HK-47: %s" % e)
            return diktering.INGEN_HK
        if not text:
            return diktering.TYST
        with self.las:
            self.nr, self.rost = self.nr % 65535 + 1, []
        self._byt(HORDE, text, bild=bild)
        return diktering.KLAR

    def kasta(self, nr):
        self._byt(TOM, nr=nr)

    def skicka(self, nr):
        """Klockan har bekräftat texten. Numret gör att bara den text som visades kan skickas, och bara en gång."""
        with self.las:
            if nr != self.nr or self.slag != HORDE:
                return
            text, bild = self.text, self.bild
            self.slag, self.text, self.tid, self.bild = VANTAR, "", time.monotonic(), None
            self._visa()
        self.lat(klipp.SKARMEN if bild else klipp.SKICKAT)
        threading.Thread(target=self._fraga, args=(nr, text, bild), name="hk47", daemon=True).start()

    def _fraga(self, nr, text, bild):
        try:
            mid = self.hk.fraga(text, bild)
            self.logg("HK-47 har fått ett meddelande från klockan%s" % (" med en skärmbild" if bild else ""))
            svar = self.hk.svar(mid, lambda: self.nr != nr or self.slag != VANTAR)
            if svar is not None:
                self._byt(SVAR, svar or "HK-47 svarade utan text.", nr)
        except hk47.HKFel as e:
            self.logg("HK-47: %s" % e)
            if self._byt(HK_FEL, str(e), nr):
                self.lat(klipp.FEL)

    def tala(self, nr):
        """Klockan vill höra svaret. HK-47:s röst kostar tecken, så den hämtas först nu och bara en gång per svar."""
        with self.las:
            if nr != self.nr or self.slag != SVAR:
                return
            if self.talar:
                self.tala_sedan = nr
                return
            self.talar, text, rost = True, self.text, self.rost
        threading.Thread(target=self._las_upp, args=(nr, text, rost), name="rost", daemon=True).start()

    def _las_upp(self, nr, text, rost):
        """Skickar rösten del för del och sist en tom del, som betyder att inget mer kommer."""
        kvar = MAX_UPPLAST
        try:
            for i, del_ in enumerate(self.hk.delar(text)):
                kvar -= len(del_)
                if i and kvar < 0:
                    break
                if i >= len(rost):
                    rost.append(self.hk.tal(del_))
                till = self.till
                if till is None or nr != self.nr or self.tala_sedan:
                    return
                till.skicka_ljud(nr, rost[i])
        except hk47.HKFel as e:
            self.logg("HK-47:s röst uteblev: %s" % e)
        finally:
            with self.las:
                self.talar, sedan, self.tala_sedan, till = False, self.tala_sedan, 0, self.till
            if sedan:   # klockan har bett om rösten igen: börja om från första delen
                self.tala(sedan)
            elif till is not None:
                till.skicka_ljud(nr, b"")


class Nav:
    def __init__(self, dikterare, knapp, hk, anteckningar, logg, fasta_ljud=None, knappar=None):
        self.dikterare, self.knapp, self.hk, self.logg = dikterare, knapp, hk, logg
        self.anteckningar, self.fasta_ljud, self.knappar = anteckningar, fasta_ljud, knappar
        self._knapplas, self._knapp_tid = threading.Lock(), 0.0
        self.samtal = Samtal(hk, logg, self.lat)
        self._halsad, self._oppnat = None, 0.0
        self.anslutning = None
        self.version, self.mik = 0, (False, False)
        self._hk, self._hk_tid = False, 0.0
        self._fel_tid = 0.0
        self._las, self._tolkningar = threading.Lock(), 0
        self._utskrift = None   # tråden som tolkar sparade anteckningar

    # ---- från klockan
    def starta(self, lage, svara, klockversion=1):
        """Tar emot ett nytt tal. Svarar med mottagaren för ljudet eller en hinderkod."""
        if lage == diktering.DIKTERA:
            return self.dikterare.starta(svara)
        if lage == diktering.ANTECKNA:
            return self._spela_in(lambda pcm, orsak: self._antecknat(svara, self._anteckna(pcm)))
        if lage == diktering.SKARMEN and klockversion < MED_SKARMBILD:
            self.logg("Fråga skärmen kräver den nya klockappen. Svara Installera när klockan frågar.")
            return diktering.FEL
        if not self.hk.igang():
            return diktering.INGEN_HK
        if lage == diktering.SKARMEN and self.dikterare.dator.skarmen_last():
            return diktering.LAST
        fraga = self._om_skarmen if lage == diktering.SKARMEN else self._hort
        return self._spela_in(lambda pcm, orsak: svara(orsak if orsak == diktering.TAPPAD else fraga(pcm)))

    def _spela_in(self, klar):
        """En inspelning som räknas tills den är färdigtolkad."""
        with self._las:
            if self._tolkningar >= MAX_TOLKNINGAR:
                return diktering.UPPTAGEN
            self._tolkningar += 1

        def tolka(pcm, orsak):
            try:
                klar(pcm, orsak)
            finally:
                with self._las:
                    self._tolkningar -= 1
        return Inspelning(tolka)

    def _om_skarmen(self, pcm):
        """Skärmen fångas när knappen släpps, före tolkningen som tar några sekunder."""
        if len(pcm) < win.BYTE_PER_SEK // 4:
            return diktering.TYST
        if self.dikterare.dator.skarmen_last():
            return diktering.LAST
        try:
            bild = self.dikterare.dator.skarmbild()
        except Exception as e:   # klockan ska alltid få ett svar
            self.logg("Skärmbilden gick inte att ta: %s: %s" % (type(e).__name__, e))
            return diktering.INGEN_BILD
        return self._hort(pcm, bild)

    def _hort(self, pcm, bild=None):
        if len(pcm) < win.BYTE_PER_SEK // 4:
            return diktering.TYST
        try:
            return self.samtal.hort(pcm, bild)
        except Exception as e:   # klockan ska alltid få ett svar
            self.logg("Fel i samtalet med HK-47: %s: %s" % (type(e).__name__, e))
            return diktering.FEL

    def _antecknat(self, svara, kod):
        """Klockan får beskedet först och ljudet sedan."""
        svara(kod)
        if kod in (diktering.ANTECKNAT, diktering.SENARE):
            self.lat(klipp.ANTECKNAT)

    def _anteckna(self, pcm):
        if len(pcm) < win.BYTE_PER_SEK // 4:
            self.logg("Anteckningen blev för kort (%.1f s)" % (len(pcm) / win.BYTE_PER_SEK))
            return diktering.TYST
        try:
            svar = {"skriven": diktering.ANTECKNAT, "senare": diktering.SENARE, "tyst": diktering.TYST}[
                self.anteckningar.spara(pcm)]
            self.logg("Anteckning på %.1f s: %s" % (len(pcm) / win.BYTE_PER_SEK,
                      {diktering.ANTECKNAT: "skriven", diktering.SENARE: "skrivs ut senare"}.get(svar, "inget tal")))
            return svar
        except Exception as e:   # klockan ska alltid få ett svar
            self.logg("Anteckningen gick inte att spara: %s: %s" % (type(e).__name__, e))
            return diktering.EJ_SPARAD

    def mikrofonen(self, pa, fran_klockan=False):
        try:
            self.mik = self.knapp.satt(pa)
        except OSError as e:
            self.logg("Mikrofonen gick inte att ställa om: %s" % e)
            self._las_mik()
            return
        if fran_klockan and not pa and not self.mik[1]:
            self.lat(klipp.MIK_AV)

    # ---- fasta ljud
    def lat(self, tillfalle):
        """Spelar ett fast ljud på klockan, om du har lagt ett klipp i mappen för tillfället."""
        till = self.anslutning
        if self.fasta_ljud is None or till is None or till.klockversion < MED_KLIPP:
            return
        try:
            ljud = self.fasta_ljud.valj(tillfalle)
        except OSError as e:
            self.logg("Ljudet till %s gick inte att läsa: %s" % (tillfalle, e))
            return
        if ljud:
            till.skicka_klipp(ljud)

    def oppnat(self, lage):
        """Klockan har valt ett läge. HK-47 svarar när det är ett av hans."""
        nu = time.monotonic()
        if lage in (diktering.HK, diktering.SKARMEN) and nu - self._oppnat >= OPPNAT_SEK:
            self._oppnat = nu
            self.lat(klipp.REDO)

    # ---- egna knappar
    def visa_knappar(self, till=None, bara_andrade=False):
        """Skickar knapparnas namn till klockan: efter hälsningen och igen när filen har sparats."""
        till = till or self.anslutning
        if self.knappar is None or till is None or till.klockversion < MED_KNAPPAR:
            return
        namn = self.knappar.namn()
        if not bara_andrade or namn != till.knappnamn:
            till.skicka_knappar(namn)

    def knapp_tryckt(self, nr, lista, till, svara):
        """Klockan har tryckt på en egen knapp i en viss lista. Den får alltid en kod till svar."""
        if self.knappar is None or not self._knapplas.acquire(blocking=False):
            svara(diktering.INGEN_KNAPP if self.knappar is None else diktering.UPPTAGEN)
            return
        threading.Thread(target=self._tryck_knapp, args=(nr, lista, till, svara), name="knapp", daemon=True).start()

    def _tryck_knapp(self, nr, lista, till, svara):
        try:
            time.sleep(max(0.0, self._knapp_tid + KNAPP_SEK - time.monotonic()))
            kod = self._kor_knapp(nr, lista, till)
            svara(kod)
            if kod == diktering.INGEN_KNAPP:
                self.visa_knappar(till)   # filen har ändrats sedan klockan fick knapparna
        finally:
            self._knapp_tid = time.monotonic()
            self._knapplas.release()

    def _knapphinder(self):
        """Inget trycks på en låst dator eller medan en tangent redan hålls nere."""
        dator = self.dikterare.dator
        if dator.skarmen_last():
            return diktering.LAST
        return diktering.UPPTAGEN if dator.upptagen() else None

    def _kor_knapp(self, nr, lista, till):
        """Koden till klockan."""
        hinder = self._knapphinder()
        if hinder is not None:
            return hinder
        knappar = self.knappar.knappar()
        if nr >= len(knappar) or not till.visar([k.namn for k in knappar], lista):
            return diktering.INGEN_KNAPP
        try:
            hinder = self.knappar.tryck(knappar[nr], self._knapphinder)
        except Exception as e:   # klockan ska alltid få ett svar
            self.logg("Knappen %s gick inte att utföra: %s: %s" % (knappar[nr].namn, type(e).__name__, e))
            return diktering.KNAPP_FEL
        if hinder is not None:
            return hinder
        self.logg("Knappen %s trycktes från klockan" % knappar[nr].namn)
        return diktering.KNAPP_KLAR

    def hors(self):
        """Läser av om datorns mikrofon är på just nu."""
        self._las_mik()
        return self.mik[1]

    # ---- läget som klockan visar
    def lage(self):
        bitar = (LAST if self.dikterare.dator.skarmen_last() else 0) | (MIK_FINNS if self.mik[0] else 0)
        bitar |= (MIK_HORS if self.mik[1] else 0) | (HK_IGANG if self._hk else 0)
        return struct.pack(">BI", bitar, self.version)

    def _las_mik(self):
        try:
            self.mik = self.knapp.lage()
        except OSError as e:
            if time.monotonic() - self._fel_tid > 60:
                self._fel_tid = time.monotonic()
                self.logg("Mikrofonernas läge gick inte att läsa: %s" % e)

    def uppdatera(self):
        """Läser av datorn på nytt. Körs av vakten, aldrig av den tråd som tar emot ljud."""
        self._las_mik()
        if time.monotonic() - self._hk_tid > 10:
            self._hk, self._hk_tid = self.hk.igang(), time.monotonic()

    def vakta(self, slut):
        """Egen tråd: håller läget färskt medan en klocka är ansluten och vaktar den avstängda mikrofonen."""
        vanta_ut = 0.0
        while not slut.wait(1.0):
            try:
                self.knapp.vakta()
                self.samtal.stada()
                if self.anslutning is not None:
                    self.uppdatera()
                    self.visa_knappar(bara_andrade=True)
                if time.monotonic() > vanta_ut:
                    vanta_ut = time.monotonic() + 60
                    self._skriv_ut_vantande()
            except Exception as e:   # vakten får aldrig dö: en avstängd mikrofon ska gå att slå på
                if time.monotonic() - self._fel_tid > 60:
                    self._fel_tid = time.monotonic()
                    self.logg("Vakten: %s: %s" % (type(e).__name__, e))

    def _skriv_ut_vantande(self):
        """I en egen tråd: en tolkning kan ta minuter, och under tiden ska mikrofonen vaktas."""
        if self._utskrift is None or not self._utskrift.is_alive():
            self._utskrift = threading.Thread(target=self._skriv_ut, name="utskrift", daemon=True)
            self._utskrift.start()

    def _skriv_ut(self):
        try:
            self.anteckningar.skriv_ut_vantande()
        except Exception as e:
            self.logg("De sparade anteckningarna gick inte att skriva ut: %s: %s" % (type(e).__name__, e))

    def ansluten(self, anslutning):
        self.anslutning, self.version = anslutning, uppdatering.version()
        self.uppdatera()
        self.samtal.koppla(anslutning)

    def halsa(self):
        """Klockan har hittat datorn och fått dess läge. Kontakten kommer och går, så hälsningen är sällsynt."""
        nu = time.monotonic()
        if self._halsad is None or nu - self._halsad >= HALSA_SEK:
            self._halsad = nu
            self.lat(klipp.ANSLUTEN)

    def franskild(self, anslutning):
        if self.anslutning is anslutning:
            self.anslutning = None
            self.samtal.koppla_ifran(anslutning)


def oppna_anteckningar():
    """Öppnar mappen med anteckningar i Utforskaren."""
    import anteckningar
    anteckningar.MAPP.mkdir(parents=True, exist_ok=True)
    os.startfile(anteckningar.MAPP)
