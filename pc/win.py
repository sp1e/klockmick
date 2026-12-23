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
# Höger Ctrl och Alt, Win, pilarna med grannar och mediatangenterna
_UTOKADE = {0xA3, 0xA5} | WIN | set(range(0x21, 0x29)) | {0x2D, 0x2E} | set(range(0xAD, 0xB4))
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
        if not tillatet(koder):
            raise ValueError("kortkommandot måste bestå av modifierare, eventuellt plus mellanslag eller F-tangent")
        self.koder, self._skicka = list(koder), skicka
        self._nere, self._las, self._stangt = [], threading.Lock(), False

    @property
    def nere(self):
        return bool(self._nere)

    def tryck(self):
        with self._las:
            if self._nere:
                return
            if self._stangt:
                raise WinFel("mottagaren avslutas")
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

    def stang(self):
        """Släpper tangenterna för gott. En diktering som just startar får inte trycka ned dem igen."""
        with self._las:
            self._stangt = True
            self._slapp_alla()

    def byt(self, koder):
        with self._las:
            if not self._nere:
                self.koder = list(koder)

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


def tillatet(koder):
    return any(k in MODIFIERARE for k in koder) and all(tillaten_tangent(k) for k in koder)


def kortkommando_text(koder):
    return " + ".join(NAMN.get(k) or "F%d" % (k - 0x6F) for k in koder)


# ------------------------------------------------------------- Wispr Flow

STANDARD = {"ptt": [0xA2, 0x5B]}


def _wisprs_installningar():
    return Path(os.environ.get("APPDATA") or Path.home() / "AppData/Roaming") / "Wispr Flow" / "config.json"


def _las_kortkommandon():
    """Alla kommandon ur Wisprs egen inställningsfil. OSError eller ValueError när den inte går att tolka."""
    ut = dict(STANDARD)
    try:
        genvagar = json.loads(_wisprs_installningar().read_text("utf-8"))["prefs"]["user"]["shortcuts"]
        for kombo, vad in reversed(list(genvagar.items())):   # finns det flera gäller det första
            if isinstance(vad, str) and vad in STANDARD:
                ut[vad] = [int(d) for d in kombo.split("+")]
    except (KeyError, TypeError, AttributeError) as e:
        raise ValueError("okänt format") from e
    return ut


def notetaker_kortkommando():
    """Tangenterna som startar Notetaker i Wispr, eller None. OSError eller ValueError när filen inte går att tolka."""
    try:
        genvagar = json.loads(_wisprs_installningar().read_text("utf-8"))["prefs"]["user"]["shortcuts"]
        kombo = next((k for k, vad in genvagar.items() if vad == "open_meeting_recorder"), None)
        return [int(d) for d in kombo.split("+")] if kombo else None
    except (KeyError, TypeError, AttributeError) as e:
        raise ValueError("okänt format") from e


def wispr_kortkommando(handling="ptt"):
    """Wisprs kommando, annars standarden: Ctrl + Win."""
    try:
        return _las_kortkommandon()[handling]
    except (OSError, ValueError):
        return STANDARD[handling]   # kontrollen visar vad som används


class Genvagar:
    """Wisprs kortkommandon. De läses om när inställningsfilen ändras, för mottagaren kan vara igång i veckor."""
    KOLL_SEK = 2.0

    def __init__(self, logg):
        self.koder, self.logg = dict(STANDARD), logg
        self._las, self._stampel, self._koll = threading.Lock(), None, 0.0
        self.las(genast=True)

    def las(self, genast=False):
        with self._las:
            nu = time.monotonic()
            if not genast and nu - self._koll < self.KOLL_SEK:
                return
            self._koll = nu
            try:
                s = _wisprs_installningar().stat()
                if (s.st_mtime_ns, s.st_size) == self._stampel:
                    return
                nya = _las_kortkommandon()
            except (OSError, ValueError):
                return   # Wispr håller på att skriva filen, eller så saknas den: det som gällde gäller än
            self._stampel = s.st_mtime_ns, s.st_size
            for handling in STANDARD:
                self._byt(handling, nya[handling])

    def _byt(self, handling, koder):
        if koder == self.koder[handling]:
            return
        namn = {"ptt": "diktering"}[handling]
        if tillatet(koder):
            self.koder[handling] = koder
            self.logg("Wisprs kortkommando för %s är %s" % (namn, kortkommando_text(koder)))
        else:
            self.logg("Wisprs kortkommando för %s kan inte användas. %s gäller."
                      % (namn, kortkommando_text(self.koder[handling])))


class WisprMick:
    """Läser Windows integritetslogg för att se om Wispr har mikrofonen öppen."""
    NYCKEL = (r"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager"
              r"\ConsentStore\microphone\NonPackaged")
    SENASTE = 3       # varje version av Wispr lämnar en nyckel efter sig, och bara de senast använda är av intresse
    LISTA_SEK = 30.0
    IGANG_SEK = 1.0   # så länge gäller svaret på när Wispr startades

    def __init__(self):
        import winreg
        self.r = winreg
        self._foljda, self._andrad, self._listad = [], None, 0.0
        self._startad, self._startad_tid = None, float("-inf")

    def _las(self, namn):
        """(starttid, stopptid), eller None om nyckeln inte går att läsa."""
        try:
            with self.r.OpenKey(self.r.HKEY_CURRENT_USER, self.NYCKEL + "\\" + namn) as k:
                return int(self.r.QueryValueEx(k, "LastUsedTimeStart")[0]), int(self.r.QueryValueEx(k, "LastUsedTimeStop")[0])
        except (OSError, ValueError, TypeError):
            return None

    def _lista(self):
        """Letar upp Wisprs nycklar igen när någon har tillkommit, till exempel efter en uppdatering av Wispr."""
        with self.r.OpenKey(self.r.HKEY_CURRENT_USER, self.NYCKEL) as k:
            antal, _, andrad = self.r.QueryInfoKey(k)
            nu = time.monotonic()
            if andrad == self._andrad and nu - self._listad < self.LISTA_SEK:
                return
            namn = [n for n in (self.r.EnumKey(k, i) for i in range(antal)) if n.lower().endswith("#wispr flow.exe")]
        tider = sorted(((self._las(n) or (0, 0))[0], n) for n in namn)
        self._foljda, self._andrad, self._listad = [n for _, n in tider[-self.SENASTE:]], andrad, nu

    def lage(self):
        """(känd, öppen nu, senaste starttid)"""
        try:
            self._lista()
        except OSError:
            return False, False, 0
        tider = [t for t in map(self._las, self._foljda) if t]
        oppnad = max((start for start, stopp in tider if stopp == 0), default=0)
        return bool(tider), oppnad > 0 and self._i_den_har_korningen(oppnad), max((t[0] for t in tider), default=0)

    def _i_den_har_korningen(self, oppnad):
        """Efter en krasch eller ett strömavbrott saknas stopptiden. Öppnades mikrofonen innan Wispr startade är det så."""
        nu = time.monotonic()
        if nu - self._startad_tid > self.IGANG_SEK:
            self._startad, self._startad_tid = wispr_startad(), nu
        return self._startad is not None and oppnad >= self._startad


class _Process(ctypes.Structure):
    _fields_ = (("storlek", wintypes.DWORD), ("anv", wintypes.DWORD), ("pid", wintypes.DWORD), ("heap", ULONG_PTR),
                ("modul", wintypes.DWORD), ("tradar", wintypes.DWORD), ("foralder", wintypes.DWORD),
                ("prio", wintypes.LONG), ("flaggor", wintypes.DWORD), ("fil", wintypes.WCHAR * 260))


kernel32.CreateToolhelp32Snapshot.argtypes = (wintypes.DWORD, wintypes.DWORD)
kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
kernel32.Process32FirstW.argtypes = kernel32.Process32NextW.argtypes = (wintypes.HANDLE, ctypes.POINTER(_Process))
kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)


def wispr_processer():
    """Process-id för alla Wispr-processer."""
    ut = set()
    h = kernel32.CreateToolhelp32Snapshot(0x2, 0)
    if h in (None, ctypes.c_void_p(-1).value):
        return ut
    try:
        p = _Process()
        p.storlek = ctypes.sizeof(p)
        finns = kernel32.Process32FirstW(h, ctypes.byref(p))
        while finns:
            if p.fil.lower() == "wispr flow.exe":
                ut.add(p.pid)
            finns = kernel32.Process32NextW(h, ctypes.byref(p))
        return ut
    finally:
        kernel32.CloseHandle(h)


def wispr_igang():
    return bool(wispr_processer())


kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.GetProcessTimes.argtypes = (wintypes.HANDLE,) + (ctypes.POINTER(ctypes.c_uint64),) * 4


def process_startad(pid):
    """Starttiden i samma mått som registrets tider (100 ns sedan år 1601), eller None."""
    h = kernel32.OpenProcess(0x1000, False, pid)
    if not h:
        return None
    try:
        tider = [ctypes.c_uint64() for _ in range(4)]
        return tider[0].value if kernel32.GetProcessTimes(h, *map(ctypes.byref, tider)) else None
    finally:
        kernel32.CloseHandle(h)


def wispr_startad():
    """När den äldsta Wispr-processen startade, eller None när Wispr inte är igång."""
    return min((t for t in map(process_startad, wispr_processer()) if t), default=None)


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
    ("waveInOpen", (ctypes.POINTER(_H), wintypes.UINT, ctypes.POINTER(_Format), ULONG_PTR, ULONG_PTR, wintypes.DWORD)),
    ("waveInPrepareHeader", (_H, ctypes.POINTER(_Huvud), wintypes.UINT)),
    ("waveInUnprepareHeader", (_H, ctypes.POINTER(_Huvud), wintypes.UINT)),
    ("waveInAddBuffer", (_H, ctypes.POINTER(_Huvud), wintypes.UINT)),
    ("waveInStart", (_H,)),
    ("waveInReset", (_H,)),
    ("waveInClose", (_H,)),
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


class LjudIn:
    """Spelar in 16 kHz mono PCM från mikrofonen som är vald i Windows."""
    VALD = 0xFFFFFFFF
    BUFFERTAR = 12

    def __init__(self, ruta, index=VALD):
        self.ruta, self.index, self.h, self.ko = ruta, index, None, deque()

    def oppna(self):
        h = _H()
        f = _Format(1, 1, TAKT, BYTE_PER_SEK, 2, 16, 0)
        fel = winmm.waveInOpen(ctypes.byref(h), self.index, ctypes.byref(f), 0, 0, 0)
        if fel:
            raise WinFel("datorns mikrofon gick inte att öppna (fel %d)" % fel)
        self.h = h
        try:
            for _ in range(self.BUFFERTAR):
                buf = ctypes.create_string_buffer(self.ruta)
                hv = _Huvud(ctypes.cast(buf, ctypes.c_void_p), self.ruta)
                self._kolla(winmm.waveInPrepareHeader(h, ctypes.byref(hv), ctypes.sizeof(hv)))
                self.ko.append((hv, buf))
                self._kolla(winmm.waveInAddBuffer(h, ctypes.byref(hv), ctypes.sizeof(hv)))
            self._kolla(winmm.waveInStart(h))
        except WinFel:
            self.stang()
            raise

    @staticmethod
    def _kolla(fel):
        if fel:
            raise WinFel("inspelningen från datorns mikrofon misslyckades (fel %d)" % fel)

    def las(self):
        """Nästa ruta, eller None om den inte är full än."""
        if self.h is None or not self.ko[0][0].flaggor & 0x1:
            return None
        hv, buf = self.ko.popleft()
        data = buf.raw[:hv.inspelat]
        self.ko.append((hv, buf))
        self._kolla(winmm.waveInAddBuffer(self.h, ctypes.byref(hv), ctypes.sizeof(hv)))
        return data

    def stang(self):
        if self.h is None:
            return
        winmm.waveInReset(self.h)
        for hv, buf in self.ko:
            winmm.waveInUnprepareHeader(self.h, ctypes.byref(hv), ctypes.sizeof(hv))
            ctypes.memset(buf, 0, len(buf))
        self.ko.clear()
        winmm.waveInClose(self.h)
        self.h = None


def nedtryckta(koder):
    return all(user32.GetAsyncKeyState(vk) & 0x8000 for vk in koder)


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


kernel32.CreateMutexW.argtypes = (ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR)
kernel32.CreateMutexW.restype = wintypes.HANDLE


def ensam(namn="Local\\Klockmick"):
    """Sant om ingen annan mottagare redan körs. Låset släpps av Windows när programmet avslutas."""
    h = kernel32.CreateMutexW(None, False, namn)
    if h and ctypes.get_last_error() == 183:
        kernel32.CloseHandle(h)
        return False
    _behall.append(h)
    return bool(h)
