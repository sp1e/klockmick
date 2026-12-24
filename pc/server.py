"""Tar emot den parkopplade klockan över TLS 1.3. Lyssnar bara på godkända nät."""
import hmac
import ipaddress
import queue
import socket
import ssl
import struct
import threading
import time
from collections import Counter, OrderedDict

import diktering
import natverk
import uppdatering

# Klockan -> datorn
START, LJUD, STOPP, PING = 0x01, 0x02, 0x03, 0x05
HEJ, MIK, HK_SKICKA, HK_KASTA, HAMTA, HK_TALA, OPPNAT, KNAPP = 0x06, 0x07, 0x08, 0x09, 0x0A, 0x0B, 0x0C, 0x0D
# Datorn -> klockan. Allt från LAGE och uppåt skickas bara till en klocka som har sagt HEJ (version 1.1 och senare).
VALKOMMEN, PONG, RESULTAT = 0x10, 0x11, 0x13
LAGE, HK_TEXT, HK_LJUD, APP, APP_BIT, KLIPP, KNAPPAR, KNAPPSVAR = 0x14, 0x15, 0x16, 0x17, 0x18, 0x19, 0x1A, 0x1B
MED_KNAPPSVAR = 6         # den första klockappen som säger vilken knapplista den visar och numrerar trycken

# Tillåten längd på det klockan skickar
LANGDER = {START: (0, 1), LJUD: (diktering.RUTA,), STOPP: (0,), PING: (0,), HEJ: (4,), MIK: (1,), HK_SKICKA: (2,),
           HK_KASTA: (2,), HAMTA: (4,), HK_TALA: (2,), OPPNAT: (1,), KNAPP: (1, 3)}

HANDSKAKNING_SEK = 5.0    # hela TLS-handskakningen, inte per paket
TYST_SEK = 8.0            # klockan pingar varannan sekund
MAX_OPROVADE = 16         # samtidiga anslutningar som inte har bevisat sin nyckel
MAX_PER_ADRESS = 2        # så att en enda enhet inte kan ta alla platser
SVAR_PER_FRAGA = 3        # klockan sänder samma sökfråga högst tre gånger
LJUDBUDGET_START = 5 * 32000
LJUDBUDGET_PER_SEK = 40000  # 1,25 gånger realtid
LAGE_SEK = 0.3            # så ofta jämförs datorns läge med det klockan visar
BIT = 16000               # största biten av en röst eller en app
MAX_HAMTNINGAR = 3        # per anslutning


class Protokollfel(Exception):
    """Klockan skickade något som protokollet inte tillåter."""


class Anslutning:
    """En godkänd klocka. All läsning och skrivning sker i en tråd, eftersom TLS-objekt inte tål annat."""

    def __init__(self, tls, nav):
        self.tls, self.nav = tls, nav
        self.ut = queue.Queue()
        self.buf = bytearray()
        self.aktiv = None
        self.stangd = threading.Event()
        self.budget, self.budget_tid = LJUDBUDGET_START, time.monotonic()
        self.ny, self.lage, self.lage_tid, self.hamtningar = False, None, 0.0, 0
        self.klockversion = 1   # tills klockan har sagt HEJ
        self.knapplas = threading.Lock()
        self.knappnamn, self.knapplista = None, 0   # de egna knapparna som klockan senast fick, och listans nummer

    def svara(self, typ, data=b""):
        self.ut.put(struct.pack(">BH", typ, len(data)) + data)

    def resultat(self, kod):
        self.svara(RESULTAT, bytes([kod]))

    def skicka_text(self, nr, slag, data):
        self.svara(HK_TEXT, struct.pack(">BH", slag, nr) + data)

    def skicka_ljud(self, nr, mp3):
        """En del av svaret som ljud. Den sista biten är märkt, så att klockan kan börja spela."""
        for i in range(0, len(mp3) or 1, BIT):
            self.svara(HK_LJUD, struct.pack(">HB", nr, i + BIT >= len(mp3)) + mp3[i:i + BIT])

    def skicka_klipp(self, ljud):
        """Ett fast ljud. Den sista biten är märkt, så att klockan vet när klippet är helt."""
        for i in range(0, len(ljud), BIT):
            self.svara(KLIPP, bytes([i + BIT >= len(ljud)]) + ljud[i:i + BIT])

    def skicka_knappar(self, namn):
        """Namnen på de egna knapparna, i den ordning klockan ska visa dem. Vad de gör stannar på datorn."""
        with self.knapplas:
            self.knappnamn, self.knapplista = list(namn), (self.knapplista + 1) % 256
            lista = bytes([self.knapplista]) if self.klockversion >= MED_KNAPPSVAR else b""
            self.svara(KNAPPAR, lista + bytes([len(namn)])
                       + b"".join(bytes([len(n.encode())]) + n.encode() for n in namn))

    def visar(self, namn, lista):
        """Sant när klockan visade de här knapparna vid trycket. Version 1.4 säger inte vilken lista den visade."""
        with self.knapplas:
            return namn == self.knappnamn and lista in (None, self.knapplista)

    def stang(self):
        self.stangd.set()

    def kor(self):
        self.svara(VALKOMMEN)
        senast = time.monotonic()
        try:
            while not self.stangd.is_set():
                self._visa_lage()
                self._skriv()
                try:
                    data = self.tls.recv(8192)
                except (TimeoutError, ssl.SSLWantReadError):
                    if time.monotonic() - senast > TYST_SEK:
                        return
                    continue
                if not data:
                    return
                senast = time.monotonic()
                self.buf += data
                self._tolka()
        finally:
            if self.ny:
                self.nav.franskild(self)
            if self.aktiv:
                self.aktiv.avsluta(diktering.TAPPAD)

    def _visa_lage(self, genast=False):
        """Skickar datorns läge när det har ändrats, eller genast som svar på en knapptryckning."""
        nu = time.monotonic()
        if not self.ny or not genast and nu - self.lage_tid < LAGE_SEK:
            return
        self.lage_tid, lage = nu, self.nav.lage()
        if genast or lage != self.lage:
            self.lage = lage
            self.svara(LAGE, lage)

    def _skriv(self):
        while True:
            try:
                data = self.ut.get_nowait()
            except queue.Empty:
                return
            self.tls.settimeout(2.0)
            self.tls.sendall(data)
            self.tls.settimeout(0.05)

    def _tolka(self):
        while len(self.buf) >= 3:
            typ, langd = self.buf[0], (self.buf[1] << 8) | self.buf[2]
            if langd not in LANGDER.get(typ, ()):
                raise Protokollfel("fel längd %d för typ %d" % (langd, typ))
            if len(self.buf) < 3 + langd:
                return
            data = bytes(self.buf[3:3 + langd])
            del self.buf[:3 + langd]
            self._hantera(typ, data)

    def _hantera(self, typ, data):
        if typ == LJUD:
            self._dra_budget(len(data))
            if self.aktiv:  # ljud efter ett nekat eller avbrutet START slängs
                self.aktiv.ljud_in(data)
        elif typ == PING:
            self.svara(PONG)
        elif typ == START:
            self._starta(data[0] if data else diktering.DIKTERA)
        elif typ == STOPP:
            if self.aktiv:
                self.aktiv.avsluta()
                self.aktiv = None
        elif typ == HEJ:
            if not self.ny:
                self.ny, self.klockversion = True, int.from_bytes(data, "big")
                self.nav.ansluten(self)
                self._visa_lage(genast=True)
                self.nav.visa_knappar(self)
                self.nav.halsa()
        elif not self.ny:
            raise Protokollfel("typ %d före HEJ" % typ)
        elif typ == MIK:
            self.nav.mikrofonen(data == b"\x01", fran_klockan=True)
            self._visa_lage(genast=True)
        elif typ == HK_SKICKA:
            self.nav.samtal.skicka(int.from_bytes(data, "big"))
        elif typ == HK_KASTA:
            self.nav.samtal.kasta(int.from_bytes(data, "big"))
        elif typ == HK_TALA:
            self.nav.samtal.tala(int.from_bytes(data, "big"))
        elif typ == HAMTA:
            self._skicka_app(int.from_bytes(data, "big"))
        elif typ == OPPNAT:
            self.nav.oppnat(data[0])
        elif typ == KNAPP:
            self._knapp(data)

    def _knapp(self, data):
        """Ett tryck på en egen knapp: numret, och från version 1.5 också listans och tryckets nummer."""
        if (len(data) == 3) != (self.klockversion >= MED_KNAPPSVAR):
            raise Protokollfel("fel längd för en knapp")
        if len(data) == 1:
            self.nav.knapp_tryckt(data[0], None, self, self.resultat)
            return
        nr, lista, tryck = data
        self.nav.knapp_tryckt(nr, lista, self, lambda kod: self.svara(KNAPPSVAR, bytes([tryck, kod])))

    def _starta(self, lage):
        if lage > diktering.HK:
            raise Protokollfel("okänt läge %d" % lage)
        if self.aktiv:   # en ny START utan STOPP: den gamla är slut
            self.aktiv.avsluta()
            self.aktiv = None
        resultat = self.nav.starta(lage, self.resultat, self.klockversion)
        if isinstance(resultat, int):
            self.resultat(resultat)
        else:
            self.aktiv = resultat

    def _skicka_app(self, version):
        """Skickar klockappen som ligger i mappen. Android på klockan kontrollerar signaturen."""
        self.hamtningar += 1
        paket = uppdatering.las()
        if paket is None or paket[0] != version or self.hamtningar > MAX_HAMTNINGAR:
            self.svara(APP, bytes(40))   # version 0: det finns inget att hämta
            return
        _, apk, summa = paket
        self.svara(APP, struct.pack(">II", version, len(apk)) + summa)
        for i in range(0, len(apk), BIT):
            self.svara(APP_BIT, apk[i:i + BIT])

    def _dra_budget(self, antal):
        nu = time.monotonic()
        self.budget = min(LJUDBUDGET_START, self.budget + (nu - self.budget_tid) * LJUDBUDGET_PER_SEK)
        self.budget_tid = nu
        self.budget -= antal
        if self.budget < 0:
            raise Protokollfel("ljud snabbare än realtid")


class Server:
    """Öppnar portarna när datorn är på ett godkänt nät och stänger dem annars."""

    def __init__(self, tls_kontext, klocka_der, soknyckel, nav, logg, port):
        self.ctx, self.klocka, self.soknyckel = tls_kontext, klocka_der, soknyckel
        self.nav, self.logg, self.port = nav, logg, port
        self.las = threading.Lock()
        self.nat, self.socklar, self.aktiv = None, (), None
        self.oprovade = Counter()  # adress -> antal
        self._nekad_logg = 0.0

    def oppna(self, nat):
        self.stang()
        tcp = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            for s in (tcp, udp):
                s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            tcp.bind((nat.ip, self.port))
            udp.bind((nat.ip, self.port + 1))
            tcp.listen(4)
        except OSError:
            tcp.close()
            udp.close()
            raise
        self.nat, self.socklar = nat, (tcp, udp)
        threading.Thread(target=self._ta_emot, args=(tcp, nat), name="tcp", daemon=True).start()
        threading.Thread(target=self._svara_sokning, args=(udp, nat), name="sokning", daemon=True).start()

    def stang(self):
        self.nat, socklar, self.socklar = None, self.socklar, ()
        for s in socklar:
            s.close()
        with self.las:
            if self.aktiv:
                self.aktiv.stang()

    def _ta_emot(self, tcp, nat):
        while True:
            try:
                s, adress = tcp.accept()
            except OSError:
                if tcp.fileno() == -1:
                    return
                time.sleep(0.1)  # en enskild anslutning gick fel, porten är kvar
                continue
            if ipaddress.ip_address(adress[0]) not in nat.subnat or not self._ta_plats(adress[0]):
                s.close()
                continue
            threading.Thread(target=self._klocka, args=(s, adress[0]), name="klocka", daemon=True).start()

    def _ta_plats(self, adress):
        with self.las:
            if self.oprovade.total() >= MAX_OPROVADE or self.oprovade[adress] >= MAX_PER_ADRESS:
                return False
            self.oprovade[adress] += 1
            return True

    def _lamna_plats(self, adress):
        with self.las:
            self.oprovade[adress] -= 1
            if not self.oprovade[adress]:
                del self.oprovade[adress]

    def _klocka(self, s, adress):
        oprovad = True
        tls = None
        try:
            tls = self._handskakning(s)
            self._lamna_plats(adress)
            oprovad = False
            self._kor(Anslutning(tls, self.nav), adress)
        except Protokollfel as e:
            self.logg("Anslutningen från %s stängdes: %s" % (adress, e))
        except (OSError, ValueError) as e:  # ssl.SSLError är ett OSError
            if oprovad:
                self._logga_nekad(adress, e)
        finally:
            if oprovad:
                self._lamna_plats(adress)
            (tls or s).close()

    def _handskakning(self, s):
        """Returnerar en krypterad anslutning till just den parkopplade klockan, annars ett undantag."""
        s.settimeout(HANDSKAKNING_SEK)
        s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        tls = self.ctx.wrap_socket(s, server_side=True, do_handshake_on_connect=False)
        # Bryter hela handskakningen efter fem sekunder, även om motparten droppar in en byte i taget.
        vakt = threading.Timer(HANDSKAKNING_SEK, _bryt, (tls,))
        vakt.daemon = True
        vakt.start()
        try:
            tls.do_handshake()
            if tls.version() != "TLSv1.3" or not hmac.compare_digest(tls.getpeercert(True) or b"", self.klocka):
                raise ssl.SSLError("fel certifikat")
        except BaseException:
            tls.close()
            raise
        finally:
            vakt.cancel()
        tls.settimeout(0.05)
        return tls

    def _kor(self, ansl, adress):
        with self.las:
            if self.aktiv:
                self.aktiv.stang()  # samma klocka har anslutit på nytt
            self.aktiv = ansl
            if self.nat is None:
                ansl.stang()
        self.logg("Klockan är ansluten (%s)" % adress)
        try:
            ansl.kor()
        finally:
            with self.las:
                kvar = self.aktiv is ansl
                if kvar:
                    self.aktiv = None
            if kvar:
                self.logg("Klockan kopplade från")

    def _logga_nekad(self, adress, fel):
        nu = time.monotonic()
        if nu - self._nekad_logg > 10:
            self._nekad_logg = nu
            self.logg("Nekade en anslutning från %s (%s)" % (adress, type(fel).__name__))

    def _svara_sokning(self, udp, nat):
        besvarade = OrderedDict()  # en inspelad fråga ska inte gå att använda om och om igen
        while True:
            try:
                paket, adress = udp.recvfrom(256)
            except OSError:
                if udp.fileno() == -1:
                    return
                continue  # t.ex. ett för stort paket
            if ipaddress.ip_address(adress[0]) not in nat.subnat:
                continue
            svar = natverk.svar_pa_sokning(self.soknyckel, paket, self.port)
            if svar and besvarade.get(paket, 0) < SVAR_PER_FRAGA:
                besvarade[paket] = besvarade.get(paket, 0) + 1
                if len(besvarade) > 1000:
                    besvarade.popitem(last=False)
                try:
                    udp.sendto(svar, adress)
                except OSError:
                    pass  # klockan frågar igen


def _bryt(tls):
    try:
        socket.socket.shutdown(tls, socket.SHUT_RDWR)
    except OSError:
        pass  # redan stängd
