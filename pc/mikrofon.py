"""Datorns mikrofoner: läs och ställ om avstängningen i Windows, och se vilka program som lyssnar."""
import ctypes
import json
import os
import threading
import time
from ctypes import wintypes
from typing import NamedTuple

import com
import identitet
import win

SPAR = identitet.MAPP / "mikrofon.json"
LEDIG_SEKUNDER = 60   # så länge ska ingen ha lyssnat innan mikrofonen slås på av sig själv
VIRTUELLA = ("cable output", "vb-audio", "steam streaming", "stereo mix", "stereomix")

_ENUM = "BCDE0395-E52F-467C-8E3D-C4579291692E"
_IENUM = "A95664D2-9614-4F35-A746-DE8DB63617E6"
_IVOLYM = "5CDF2C82-841E-4546-9722-0CF74078229A"
_ISESSIONER = "77AA99A0-1BD6-484F-8BC7-2C654C9A9B6F"
_ISESSION2 = "BFB7FF88-7239-4FC9-8FA2-07C950BE9C6D"
_NAMN = "a45c254e-df1c-4efd-8020-67d146a850e0"
_INSPELNING, _AKTIV, _PEKARE = 1, 1, ctypes.c_void_p


class _Nyckel(ctypes.Structure):
    _fields_ = (("format", ctypes.c_byte * 16), ("pid", wintypes.DWORD))


class _Varde(ctypes.Structure):
    _fields_ = (("typ", ctypes.c_ushort), ("r", ctypes.c_ushort * 3), ("p", ctypes.c_void_p), ("q", ctypes.c_void_p))


class Mikrofon(NamedTuple):
    id: str
    namn: str
    avstangd: bool
    lyssnare: frozenset   # process-id för program som spelar in just nu

    @property
    def virtuell(self):
        return any(v in self.namn.lower() for v in VIRTUELLA)


def _id(enhet):
    p = ctypes.c_void_p()
    enhet.anropa(5, (ctypes.POINTER(_PEKARE),), ctypes.byref(p))
    return com.text(p)


def _namn(enhet):
    egenskaper = enhet.hamta(4, (wintypes.DWORD,), 0)
    nyckel, varde = _Nyckel(com.guid(_NAMN), 14), _Varde()
    egenskaper.anropa(5, (_PEKARE, _PEKARE), ctypes.byref(nyckel), ctypes.byref(varde))
    try:
        return ctypes.wstring_at(varde.p) if varde.typ == 31 and varde.p else ""
    finally:
        com.ole32.PropVariantClear(ctypes.byref(varde))


def _volym(enhet):
    return enhet.hamta(3, (_PEKARE, wintypes.DWORD, _PEKARE), ctypes.byref(com.guid(_IVOLYM)), 1, None)


def _avstangd(enhet):
    ut = wintypes.BOOL()
    _volym(enhet).anropa(15, (_PEKARE,), ctypes.byref(ut))
    return bool(ut.value)


def _lyssnare(enhet):
    """Process-id för alla som spelar in från enheten just nu."""
    lista = enhet.hamta(3, (_PEKARE, wintypes.DWORD, _PEKARE), ctypes.byref(com.guid(_ISESSIONER)), 1, None).hamta(5, ())
    antal, ut = ctypes.c_int(), set()
    lista.anropa(3, (_PEKARE,), ctypes.byref(antal))
    for i in range(antal.value):
        session = lista.hamta(4, (ctypes.c_int,), i)
        lage, pid = ctypes.c_int(), wintypes.DWORD()
        session.anropa(3, (_PEKARE,), ctypes.byref(lage))
        if lage.value == _AKTIV:
            session.som(_ISESSION2).anropa(14, (_PEKARE,), ctypes.byref(pid))
            ut.add(pid.value)
    return frozenset(ut)


class Ljudsystem:
    """Windows mikrofoner. Testerna byter ut den mot en simulering."""

    def _enheter(self):
        alla = com.skapa(_ENUM, _IENUM).hamta(3, (ctypes.c_int, wintypes.DWORD), _INSPELNING, _AKTIV)
        antal = ctypes.c_uint()
        alla.anropa(3, (_PEKARE,), ctypes.byref(antal))
        return [alla.hamta(4, (ctypes.c_uint,), i) for i in range(antal.value)]

    def mikrofoner(self):
        ut = []
        for e in self._enheter():
            try:
                ut.append(Mikrofon(_id(e), _namn(e), _avstangd(e), _lyssnare(e)))
            except OSError:
                continue   # enheten drogs ur medan den lästes
        return ut

    def satt(self, ident, avstangd):
        """Falskt om mikrofonen inte är inkopplad."""
        for e in self._enheter():
            if _id(e) == ident:
                _volym(e).anropa(14, (wintypes.BOOL, _PEKARE), avstangd, None)
                return True
        return False

    def standard(self):
        """Namnet på den mikrofon som är vald i Windows, eller tomt."""
        com.starta()
        try:
            return _namn(com.skapa(_ENUM, _IENUM).hamta(4, (ctypes.c_int, ctypes.c_int), _INSPELNING, 0))
        except OSError:
            return ""


def wispr_har_fel_mikrofon(mikrofoner):
    """Sant när Wispr bevisligen spelar in från en annan mikrofon än ljudkabeln."""
    wispr = win.wispr_processer()
    horda = [m for m in mikrofoner if m.lyssnare & wispr]
    return bool(horda) and all(not m.virtuell for m in horda)


class Knapp:
    """Stänger av alla riktiga mikrofoner på en gång och slår på dem igen.

    Avstängningen ligger kvar när klockan tappar kontakten. Den upphör när någon slår på mikrofonen, när mottagaren
    avslutas eller när mötet är slut, alltså när inget program har lyssnat på en stund.

    Windows minns avstängningen för varje mikrofon. Ett headset som är urkopplat när ljudet slås på igen står därför i
    skuld tills det har kopplats in och slagits på.
    """

    def __init__(self, ljud, logg):
        self.ljud, self.logg = ljud, logg
        self.las = threading.RLock()
        self.av = False   # någon har bett om tystnad
        self.vara, self.skuld = set(), set()   # avstängda av oss, och de av dem som ska slås på när de kopplas in
        self.kanda = set()   # alla som har varit tysta sedan avstängningen
        self.anvand, self.ledig_sedan, self._fel_tid = False, None, 0.0

    def _riktiga(self):
        return [m for m in self.ljud.mikrofoner() if not m.virtuell]

    def lage(self):
        """(finns någon mikrofon, kan någon höras)"""
        alla = self._riktiga()
        return bool(alla), any(not m.avstangd for m in alla)

    def satt(self, pa):
        """Slår på eller stänger av och svarar med läget som Windows sedan visar."""
        with self.las:
            alla = self._riktiga()
            if pa:
                self._slapp({m.id for m in alla})
                self.logg("Mikrofonen är på")
            else:
                self.av, self.anvand, self.ledig_sedan = True, False, None
                self._tysta(alla)
                self.logg("Mikrofonen är avstängd i alla program")
            return self.lage()

    def _tysta(self, mikrofoner):
        nya = {m.id for m in mikrofoner if not m.avstangd}
        self._spara(self.vara | self.skuld | nya, set())   # före avstängningen: en krasch ska gå att reparera
        missade = self._stall(nya, True)   # vakten försöker igen med dem
        self.kanda = (self.kanda | {m.id for m in mikrofoner}) - missade

    def _slapp(self, idn=frozenset()):
        """Slår på det som är avstängt av oss, och idn."""
        vara = self.vara | self.skuld
        self._spara(set(), vara)   # före påslaget, så att inget glöms om det avbryts
        self.av, self.kanda = False, set()
        kvar = self._stall(vara | set(idn), False) & vara
        self._spara(set(), kvar)
        if kvar:
            self.logg("Mikrofoner som slås på först när de kopplas in igen: %d" % len(kvar))

    def _stall(self, idn, avstangd):
        """Ställer om var och en och returnerar dem som inte gick att nå."""
        missade = set()
        for ident in idn:
            try:
                if not self.ljud.satt(ident, avstangd):
                    missade.add(ident)
            except OSError as e:
                missade.add(ident)
                if time.monotonic() - self._fel_tid > 60:
                    self._fel_tid = time.monotonic()
                    self.logg("En mikrofon gick inte att ställa om: %s" % e)
        return missade

    def aterstall(self):
        """Slår på det som Klockmick har stängt av, även efter en krasch."""
        with self.las:
            if not self.vara | self.skuld:
                try:
                    self.skuld = set(json.loads(SPAR.read_text("utf-8")))
                except FileNotFoundError:
                    return
                except (OSError, ValueError, TypeError) as e:
                    self.logg("Mikrofonens sparade läge gick inte att läsa: %s" % e)
            if self.vara | self.skuld:
                self.logg("Mikrofonen slås på igen")
            self._slapp()

    def vakta(self):
        """Körs ungefär varje sekund."""
        with self.las:
            if self.av:
                self._vakta_tystnaden(self._riktiga())
            elif self.skuld:
                inkopplade = {m.id for m in self._riktiga()} & self.skuld
                klara = inkopplade - self._stall(inkopplade, False)
                if klara:
                    self._spara(set(), self.skuld - klara)
                    self.logg("En mikrofon som kopplades in igen är på")

    def _vakta_tystnaden(self, alla):
        if any(m.id in self.kanda and not m.avstangd for m in alla):
            self.logg("Mikrofonen slogs på från datorn")
            self._slapp()
            return
        nya = [m for m in alla if m.id not in self.kanda]   # ett headset som kopplas in under mötet ska också vara tyst
        if nya:
            self._tysta(nya)
        self._vakta_slutet(alla)

    def _vakta_slutet(self, alla):
        nu = time.monotonic()
        if any(m.lyssnare - {os.getpid()} for m in alla):
            self.anvand, self.ledig_sedan = True, None
        elif self.anvand:
            self.ledig_sedan = self.ledig_sedan or nu
            if nu - self.ledig_sedan > LEDIG_SEKUNDER:
                self.logg("Inget program lyssnar längre. Mikrofonen slås på igen.")
                self._slapp()

    def _spara(self, vara, skuld):
        self.vara, self.skuld = set(vara), set(skuld)
        if vara | skuld:
            identitet.skriv(SPAR, json.dumps(sorted(vara | skuld)).encode())
        else:
            SPAR.unlink(missing_ok=True)
