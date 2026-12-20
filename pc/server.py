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

# Klockan -> datorn
START, LJUD, STOPP, PING = 0x01, 0x02, 0x03, 0x05
# Datorn -> klockan
VALKOMMEN, PONG, RESULTAT = 0x10, 0x11, 0x13

HANDSKAKNING_SEK = 5.0    # hela TLS-handskakningen, inte per paket
TYST_SEK = 8.0            # klockan pingar varannan sekund
MAX_OPROVADE = 16         # samtidiga anslutningar som inte har bevisat sin nyckel
MAX_PER_ADRESS = 2        # så att en enda enhet inte kan ta alla platser
SVAR_PER_FRAGA = 3        # klockan sänder samma sökfråga högst tre gånger
LJUDBUDGET_START = 5 * 32000
LJUDBUDGET_PER_SEK = 40000  # 1,25 gånger realtid


class Protokollfel(Exception):
    """Klockan skickade något som protokollet inte tillåter."""


class Anslutning:
    """En godkänd klocka. All läsning och skrivning sker i en tråd, eftersom TLS-objekt inte tål annat."""

    def __init__(self, tls, dikterare):
        self.tls, self.dikterare = tls, dikterare
        self.ut = queue.Queue()
        self.buf = bytearray()
        self.aktiv = None
        self.stangd = threading.Event()
        self.budget, self.budget_tid = LJUDBUDGET_START, time.monotonic()

    def svara(self, typ, data=b""):
        self.ut.put(struct.pack(">BH", typ, len(data)) + data)

    def stang(self):
        self.stangd.set()

    def kor(self):
        self.svara(VALKOMMEN)
        senast = time.monotonic()
        try:
            while not self.stangd.is_set():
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
            if self.aktiv:
                self.aktiv.avsluta(diktering.TAPPAD)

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
            if langd != (diktering.RUTA if typ == LJUD else 0):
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
            resultat = self.dikterare.starta(lambda kod: self.svara(RESULTAT, bytes([kod])))
            if isinstance(resultat, int):
                self.svara(RESULTAT, bytes([resultat]))
            else:
                self.aktiv = resultat
        elif typ == STOPP:
            if self.aktiv:
                self.aktiv.avsluta()
                self.aktiv = None
        else:
            raise Protokollfel("okänd typ %d" % typ)

    def _dra_budget(self, antal):
        nu = time.monotonic()
        self.budget = min(LJUDBUDGET_START, self.budget + (nu - self.budget_tid) * LJUDBUDGET_PER_SEK)
        self.budget_tid = nu
        self.budget -= antal
        if self.budget < 0:
            raise Protokollfel("ljud snabbare än realtid")


class Server:
    """Öppnar portarna när datorn är på ett godkänt nät och stänger dem annars."""

    def __init__(self, tls_kontext, klocka_der, soknyckel, dikterare, logg, port):
        self.ctx, self.klocka, self.soknyckel = tls_kontext, klocka_der, soknyckel
        self.dikterare, self.logg, self.port = dikterare, logg, port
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
            self._kor(Anslutning(tls, self.dikterare), adress)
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
