"""Windows-anrop: tangenter, ljud ut, låst skärm, DPAPI och Wisprs mikrofonstatus. Bara standardbiblioteket."""
import ctypes
import json
import os
import threading
import time
from collections import deque
from ctypes import wintypes
from pathlib import Path

TAKT = 16000
BYTE_PER_SEK = TAKT * 2

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
winmm = ctypes.WinDLL("winmm")
ULONG_PTR = ctypes.c_size_t


class WinFel(Exception):
    """Ett Windows-anrop misslyckades."""


# ------------------------------------------------------------------ DPAPI

class _Blob(ctypes.Structure):
    _fields_ = (("langd", wintypes.DWORD), ("data", ctypes.c_void_p))


for _f in (crypt32.CryptProtectData, crypt32.CryptUnprotectData):
    _f.argtypes = (ctypes.POINTER(_Blob), ctypes.c_void_p, ctypes.POINTER(_Blob), ctypes.c_void_p,
                   ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(_Blob))
    _f.restype = wintypes.BOOL
kernel32.LocalFree.argtypes = (ctypes.c_void_p,)
kernel32.LocalFree.restype = ctypes.c_void_p
_UI_FORBJUDET = 0x1
_ENTROPI = b"klockmick-v1"


def _dpapi(funktion, data):
    buf, ent = ctypes.create_string_buffer(data, len(data)), ctypes.create_string_buffer(_ENTROPI, len(_ENTROPI))
    in_ = _Blob(len(data), ctypes.cast(buf, ctypes.c_void_p))
    e = _Blob(len(_ENTROPI), ctypes.cast(ent, ctypes.c_void_p))
    ut = _Blob()
    if not funktion(ctypes.byref(in_), None, ctypes.byref(e), None, None, _UI_FORBJUDET, ctypes.byref(ut)):
        raise WinFel("DPAPI misslyckades (fel %d)" % ctypes.get_last_error())
    try:
        return ctypes.string_at(ut.data, ut.langd)
    finally:
        kernel32.LocalFree(ut.data)


def skydda(data):
    """Krypterar så att bara den här Windows-användaren på den här datorn kan läsa."""
    return _dpapi(crypt32.CryptProtectData, data)


def las_upp(data):
    return _dpapi(crypt32.CryptUnprotectData, data)


# -------------------------------------------------------------- låst skärm

user32.OpenInputDesktop.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
user32.OpenInputDesktop.restype = wintypes.HANDLE
user32.CloseDesktop.argtypes = (wintypes.HANDLE,)
user32.GetUserObjectInformationW.argtypes = (wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD,
                                             ctypes.POINTER(wintypes.DWORD))


def skarmen_last():
    """Sant när inloggnings- eller UAC-skrivbordet har fokus."""
    h = user32.OpenInputDesktop(0, False, 0x0001)
    if not h:
        return True
    try:
        namn, behov = ctypes.create_unicode_buffer(128), wintypes.DWORD()
        ok = user32.GetUserObjectInformationW(h, 2, namn, ctypes.sizeof(namn), ctypes.byref(behov))
        return not ok or namn.value.lower() != "default"
    finally:
        user32.CloseDesktop(h)


# --------------------------------------------------------------- tangenter

class _Mus(ctypes.Structure):
    _fields_ = (("dx", wintypes.LONG), ("dy", wintypes.LONG), ("data", wintypes.DWORD), ("flaggor", wintypes.DWORD),
                ("tid", wintypes.DWORD), ("extra", ULONG_PTR))


class _Tangent(ctypes.Structure):
    _fields_ = (("vk", wintypes.WORD), ("scan", wintypes.WORD), ("flaggor", wintypes.DWORD),
                ("tid", wintypes.DWORD), ("extra", ULONG_PTR))


class _Union(ctypes.Union):
    _fields_ = (("mus", _Mus), ("tangent", _Tangent))


class _Input(ctypes.Structure):
    _fields_ = (("typ", wintypes.DWORD), ("u", _Union))


user32.SendInput.argtypes = (wintypes.UINT, ctypes.POINTER(_Input), ctypes.c_int)
user32.SendInput.restype = wintypes.UINT
user32.MapVirtualKeyW.argtypes = (wintypes.UINT, wintypes.UINT)
user32.MapVirtualKeyW.restype = wintypes.UINT
user32.GetAsyncKeyState.argtypes = (ctypes.c_int,)
user32.GetAsyncKeyState.restype = ctypes.c_short

WIN = {0x5B, 0x5C}
MODIFIERARE = {0xA0, 0xA1, 0xA2, 0xA3, 0xA4, 0xA5} | WIN
_UTOKADE = {0xA3, 0xA5} | WIN
NAMN = {0xA0: "vänster Skift", 0xA1: "höger Skift", 0xA2: "vänster Ctrl", 0xA3: "höger Ctrl", 0xA4: "vänster Alt",
        0xA5: "höger Alt", 0x5B: "vänster Win", 0x5C: "höger Win", 0x20: "Mellanslag"}


def skicka_tangent(vk, upp):
    inp = _Input()
    inp.typ = 1
    flaggor = (0x2 if upp else 0) | (0x1 if vk in _UTOKADE else 0)
    inp.u.tangent = _Tangent(vk, user32.MapVirtualKeyW(vk, 0) & 0xFF, flaggor, 0, 0)
    if user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(_Input)) != 1:
        raise WinFel("Windows tog inte emot tangenttrycket")


def modifierare_nere():
    return any(user32.GetAsyncKeyState(vk) & 0x8000 for vk in MODIFIERARE)


class Kortkommando:
    """Håller och släpper Wisprs kortkommando. Win släpps sist så att Startmenyn inte öppnas."""

    def __init__(self, koder, skicka=skicka_tangent):
        if not koder or not any(k in MODIFIERARE for k in koder) or not all(tillaten_tangent(k) for k in koder):
            raise ValueError("kortkommandot måste bestå av modifierare, eventuellt plus mellanslag eller F-tangent")
        self.koder, self._skicka = list(koder), skicka
        self._nere, self._las = [], threading.Lock()

    @property
    def nere(self):
        return bool(self._nere)

    def tryck(self):
        with self._las:
            if self._nere:
                return
            try:
                for vk in self.koder:
                    # Noteras före anropet: hellre ett släpp för mycket än en tangent som fastnar.
                    self._nere.append(vk)
                    self._skicka(vk, False)
                    time.sleep(0.012)
            except Exception:
                self._slapp_alla()
                raise

    def slapp(self):
        with self._las:
            self._slapp_alla()

    def _slapp_alla(self):
        ordning = [k for k in self._nere if k not in WIN] + [k for k in self._nere if k in WIN]
        kvar = []
        for vk in ordning:
            for _ in range(3):
                try:
                    self._skicka(vk, True)
                    break
                except WinFel:
                    time.sleep(0.02)
            else:
                kvar.append(vk)
        self._nere = kvar


def tillaten_tangent(vk):
    return vk in MODIFIERARE or vk == 0x20 or 0x70 <= vk <= 0x87


def kortkommando_text(koder):
    return " + ".join(NAMN.get(k) or "F%d" % (k - 0x6F) for k in koder)


# ------------------------------------------------------------- Wispr Flow

def wispr_kortkommando():
    """Wisprs tryck-och-prata-kommando ur dess egen inställningsfil, annars standarden Ctrl + Win."""
    standard = [0xA2, 0x5B]
    bas = os.environ.get("APPDATA")
    if not bas:
        return standard
    try:
        genvagar = json.loads((Path(bas) / "Wispr Flow" / "config.json").read_text("utf-8"))["prefs"]["user"]["shortcuts"]
        for kombo, handling in genvagar.items():
            if handling == "ptt":
                return [int(d) for d in kombo.split("+")]
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass  # filen saknas eller har nytt format: standarden gäller, och kontrollen visar vad som används
    return standard


class WisprMick:
    """Läser Windows integritetslogg för att se om Wispr har mikrofonen öppen."""
    NYCKEL = (r"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager"
              r"\ConsentStore\microphone\NonPackaged")

    def __init__(self):
        import winreg
        self.r = winreg

    def _undernycklar(self):
        ut = []
        try:
            with self.r.OpenKey(self.r.HKEY_CURRENT_USER, self.NYCKEL) as k:
                for i in range(self.r.QueryInfoKey(k)[0]):
                    namn = self.r.EnumKey(k, i)
                    if namn.lower().endswith("#wispr flow.exe"):
                        ut.append(namn)
        except OSError:
            return []
        return ut

    def lage(self):
        """(känd, öppen nu, senaste starttid)"""
        kand, oppen, senast = False, False, 0
        for namn in self._undernycklar():
            try:
                with self.r.OpenKey(self.r.HKEY_CURRENT_USER, self.NYCKEL + "\\" + namn) as k:
                    start = int(self.r.QueryValueEx(k, "LastUsedTimeStart")[0])
                    stopp = int(self.r.QueryValueEx(k, "LastUsedTimeStop")[0])
            except (OSError, ValueError, TypeError):
                continue
            kand, senast = True, max(senast, start)
            oppen = oppen or (start > 0 and stopp == 0)
        return kand, oppen, senast


class _Process(ctypes.Structure):
    _fields_ = (("storlek", wintypes.DWORD), ("anv", wintypes.DWORD), ("pid", wintypes.DWORD), ("heap", ULONG_PTR),
                ("modul", wintypes.DWORD), ("tradar", wintypes.DWORD), ("foralder", wintypes.DWORD),
                ("prio", wintypes.LONG), ("flaggor", wintypes.DWORD), ("fil", wintypes.WCHAR * 260))


kernel32.CreateToolhelp32Snapshot.argtypes = (wintypes.DWORD, wintypes.DWORD)
kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
kernel32.Process32FirstW.argtypes = kernel32.Process32NextW.argtypes = (wintypes.HANDLE, ctypes.POINTER(_Process))
kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)


def wispr_igang():
    h = kernel32.CreateToolhelp32Snapshot(0x2, 0)
    if h in (None, ctypes.c_void_p(-1).value):
        return False
    try:
        p = _Process()
        p.storlek = ctypes.sizeof(p)
        finns = kernel32.Process32FirstW(h, ctypes.byref(p))
        while finns:
            if p.fil.lower() == "wispr flow.exe":
                return True
            finns = kernel32.Process32NextW(h, ctypes.byref(p))
        return False
    finally:
        kernel32.CloseHandle(h)


# ----------------------------------------------------------------- ljud ut

class _Format(ctypes.Structure):
    _fields_ = (("tagg", wintypes.WORD), ("kanaler", wintypes.WORD), ("takt", wintypes.DWORD),
                ("byte_sek", wintypes.DWORD), ("block", wintypes.WORD), ("bitar", wintypes.WORD), ("cb", wintypes.WORD))


class _Huvud(ctypes.Structure):
    _fields_ = (("data", ctypes.c_void_p), ("langd", wintypes.DWORD), ("inspelat", wintypes.DWORD),
                ("anv", ULONG_PTR), ("flaggor", wintypes.DWORD), ("varv", wintypes.DWORD),
                ("nasta", ctypes.c_void_p), ("res", ULONG_PTR))


class _UtEnhet(ctypes.Structure):
    _fields_ = (("mid", wintypes.WORD), ("pid", wintypes.WORD), ("ver", wintypes.UINT), ("namn", wintypes.WCHAR * 32),
                ("format", wintypes.DWORD), ("kanaler", wintypes.WORD), ("r", wintypes.WORD), ("stod", wintypes.DWORD))


_H = wintypes.HANDLE
for _namn, _arg in (
    ("waveOutGetNumDevs", ()),
    ("waveOutGetDevCapsW", (ULONG_PTR, ctypes.POINTER(_UtEnhet), wintypes.UINT)),
    ("waveOutOpen", (ctypes.POINTER(_H), wintypes.UINT, ctypes.POINTER(_Format), ULONG_PTR, ULONG_PTR, wintypes.DWORD)),
    ("waveOutPrepareHeader", (_H, ctypes.POINTER(_Huvud), wintypes.UINT)),
    ("waveOutUnprepareHeader", (_H, ctypes.POINTER(_Huvud), wintypes.UINT)),
    ("waveOutWrite", (_H, ctypes.POINTER(_Huvud), wintypes.UINT)),
    ("waveOutReset", (_H,)),
    ("waveOutClose", (_H,)),
):
    getattr(winmm, _namn).argtypes = _arg
    getattr(winmm, _namn).restype = wintypes.UINT

# Bara virtuella kablar. Rösten ska aldrig kunna spelas upp i en högtalare.
KABLAR = (("cable input", "CABLE Output (VB-Audio Virtual Cable)"),
          ("vb-audio virtual", "CABLE Output (VB-Audio Virtual Cable)"),   # Windows kan döpa den till "Högtalare (VB-Audio ..."
          ("steam streaming mic", "Microphone (Steam Streaming Microphone)"))


def hitta_kabel():
    """(index, namn, mikrofonens namn i Wispr) eller None."""
    enheter = []
    for i in range(winmm.waveOutGetNumDevs()):
        e = _UtEnhet()
        if winmm.waveOutGetDevCapsW(i, ctypes.byref(e), ctypes.sizeof(e)) == 0:
            enheter.append((i, e.namn))
    for borjan, mick in KABLAR:
        for i, namn in enheter:
            # "Steam Streaming Microphone" syns som "Högtalare (Steam Streaming Mic..."
            if namn.lower().startswith(borjan) or "(" + borjan in namn.lower():
                return i, namn, mick
    return None


class LjudUt:
    """Spelar 16 kHz mono PCM i kö till en enhet."""

    def __init__(self, index):
        self.index, self.h = index, None
        self.ko, self.las = deque(), threading.Lock()

    def oppna(self):
        with self.las:
            h = _H()
            f = _Format(1, 1, TAKT, BYTE_PER_SEK, 2, 16, 0)
            fel = winmm.waveOutOpen(ctypes.byref(h), self.index, ctypes.byref(f), 0, 0, 0)
            if fel:
                raise WinFel("ljudkabeln gick inte att öppna (fel %d)" % fel)
            self.h = h

    def spela(self, pcm):
        with self.las:
            if self.h is None:
                raise WinFel("ljudkabeln är stängd")
            self._stada()
            buf = ctypes.create_string_buffer(pcm, len(pcm))
            hv = _Huvud(ctypes.cast(buf, ctypes.c_void_p), len(pcm))
            storlek = ctypes.sizeof(hv)
            fel = winmm.waveOutPrepareHeader(self.h, ctypes.byref(hv), storlek)
            if not fel:
                fel = winmm.waveOutWrite(self.h, ctypes.byref(hv), storlek)
                if fel:
                    winmm.waveOutUnprepareHeader(self.h, ctypes.byref(hv), storlek)
            if fel:
                raise WinFel("uppspelningen i ljudkabeln misslyckades (fel %d)" % fel)
            self.ko.append((hv, buf))

    def _stada(self):
        while self.ko and self.ko[0][0].flaggor & 0x1:
            hv, buf = self.ko.popleft()
            winmm.waveOutUnprepareHeader(self.h, ctypes.byref(hv), ctypes.sizeof(hv))
            ctypes.memset(buf, 0, len(buf))

    def kvar(self):
        """Sekunder ljud som inte har spelats färdigt."""
        with self.las:
            if self.h is None:
                return 0.0
            self._stada()
            return sum(len(b) for _, b in self.ko) / BYTE_PER_SEK

    def stang(self):
        with self.las:
            if self.h is None:
                return
            winmm.waveOutReset(self.h)
            for hv, buf in self.ko:
                winmm.waveOutUnprepareHeader(self.h, ctypes.byref(hv), ctypes.sizeof(hv))
                ctypes.memset(buf, 0, len(buf))
            self.ko.clear()
            winmm.waveOutClose(self.h)
            self.h = None


# ------------------------------------------------------------ fönstret stängs

_Avslut = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.DWORD)
kernel32.SetConsoleCtrlHandler.argtypes = (_Avslut, wintypes.BOOL)
_behall = []


def vid_avslut(funktion):
    """Kör funktionen när konsolfönstret stängs, så att inga tangenter fastnar."""
    def hanterare(_typ):
        funktion()
        return False
    cb = _Avslut(hanterare)
    _behall.append(cb)
    kernel32.SetConsoleCtrlHandler(cb, True)
