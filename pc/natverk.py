"""Nätlåset (bara godkända nät) och den signerade sökningen som låter klockan hitta datorn."""
import ctypes
import hashlib
import hmac
import ipaddress
import os
import re
import socket
import struct
import subprocess
from ctypes import wintypes
from typing import NamedTuple

iphlpapi = ctypes.WinDLL("iphlpapi")
iphlpapi.GetIpForwardTable.argtypes = iphlpapi.GetIpAddrTable.argtypes = (
    ctypes.c_void_p, ctypes.POINTER(wintypes.ULONG), wintypes.BOOL)
iphlpapi.SendARP.argtypes = (wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, ctypes.POINTER(wintypes.ULONG))


class Nat(NamedTuple):
    ip: str
    prefix: int
    avtryck: str  # routerns MAC-adress plus subnät

    @property
    def subnat(self):
        return ipaddress.ip_network("%s/%d" % (self.ip, self.prefix), strict=False)


def _tabell(funktion, radlangd):
    """Läser en Windows-tabell: antal rader (DWORD) följt av raderna."""
    storlek = wintypes.ULONG(0)
    funktion(None, ctypes.byref(storlek), False)
    for _ in range(3):
        buf = ctypes.create_string_buffer(max(storlek.value, 4))
        if funktion(buf, ctypes.byref(storlek), False) == 0:
            antal = struct.unpack_from("<I", buf)[0]
            return [buf.raw[4 + i * radlangd:4 + (i + 1) * radlangd] for i in range(antal)]
    return []


def _mac(ip4):
    mac, langd = ctypes.create_string_buffer(8), wintypes.ULONG(6)
    if iphlpapi.SendARP(struct.unpack("<I", ip4)[0], 0, mac, ctypes.byref(langd)) or langd.value != 6:
        return None
    return mac.raw[:6]


def svarar(ip):
    """Sant om enheten svarar på det lokala nätet, även när alla dess portar är stängda."""
    return _mac(socket.inet_aton(ip)) is not None


def wifinamn():
    """Namnet på det wifi datorn är ansluten till, eller None om Windows inte lämnar ut det."""
    netsh = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "netsh.exe")
    teckentabell = ctypes.windll.kernel32.GetConsoleOutputCP() or ctypes.windll.kernel32.GetOEMCP()
    try:
        ut = subprocess.run([netsh, "wlan", "show", "interfaces"], capture_output=True, timeout=10).stdout
    except (OSError, subprocess.TimeoutExpired):
        return None
    traff = re.search(r"^\s*SSID\s*: (.+?)\s*$", ut.decode("cp%d" % teckentabell, "replace"), re.MULTILINE)
    return traff[1] if traff else None


def aktuella_nat():
    """Alla nät med en router som svarar, bästa vägen först. VPN saknar router-MAC och faller bort."""
    adresser = {}
    for rad in _tabell(iphlpapi.GetIpAddrTable, 24):
        ip, index, mask = rad[:4], rad[4:8], rad[8:12]
        adresser.setdefault(index, []).append((ip, mask))
    vagar = []
    for rad in _tabell(iphlpapi.GetIpForwardTable, 56):
        if rad[:8] == bytes(8) and rad[12:16] != bytes(4):  # standardväg med router
            vagar.append((struct.unpack("<I", rad[36:40])[0], rad[12:16], rad[16:20]))
    ut = []
    for _metrik, router, index in sorted(vagar):
        for ip, mask in adresser.get(index, ()):
            nat = ipaddress.ip_network((ip, socket.inet_ntoa(mask)), strict=False)
            if ipaddress.ip_address(router) not in nat or nat.prefixlen < 16:
                continue
            mac = _mac(router)
            if mac:
                ut.append(Nat(socket.inet_ntoa(ip), nat.prefixlen, "%s %s" % (mac.hex(":"), nat)))
    return ut


# Sökning: klockan sänder FRAGA + slumptal + HMAC, datorn svarar SVAR + port + HMAC över samma slumptal.
# Svaret är kortare än frågan och ger bara en adress att prova; TLS avgör sedan om datorn är äkta.
FRAGA, SVAR = b"KMIC?\x01", b"KMIC!\x01"
FRAGA_LANGD, SVAR_LANGD = 6 + 16 + 32, 6 + 2 + 32


def _mac256(nyckel, *delar):
    return hmac.new(nyckel, b"".join(delar), hashlib.sha256).digest()


def svar_pa_sokning(nyckel, paket, port):
    """Svarspaketet, eller None om frågan inte är signerad med rätt nyckel."""
    if len(paket) != FRAGA_LANGD or paket[:6] != FRAGA:
        return None
    slump, tagg = paket[6:22], paket[22:]
    if not hmac.compare_digest(tagg, _mac256(nyckel, FRAGA, slump)):
        return None
    p = struct.pack(">H", port)
    return SVAR + p + _mac256(nyckel, SVAR, slump, p)
