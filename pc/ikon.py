"""Ikonen vid klockan i aktivitetsfältet, ritad och styrd med Windows egna anrop."""
import ctypes
import math
from ctypes import wintypes

user32 = ctypes.WinDLL("user32", use_last_error=True)
shell32 = ctypes.WinDLL("shell32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

ANSLUTEN, VANTAR, FEL, TYST = (45, 212, 191), (142, 142, 147), (255, 176, 32), (255, 69, 58)
_STORLEK = 32
_LRESULT = ctypes.c_ssize_t
_Fonsterproc = ctypes.WINFUNCTYPE(_LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
_WM_DESTROY, _WM_CLOSE, _WM_ENDSESSION, _WM_TIMER = 0x02, 0x10, 0x16, 0x113
_WM_IKON, _WM_LBUTTONUP, _WM_RBUTTONUP = 0x8001, 0x202, 0x205


class _Klass(ctypes.Structure):
    _fields_ = (("stil", wintypes.UINT), ("proc", _Fonsterproc), ("a", ctypes.c_int), ("b", ctypes.c_int),
                ("inst", wintypes.HINSTANCE), ("ikon", wintypes.HICON), ("pekare", wintypes.HANDLE),
                ("bakgrund", wintypes.HBRUSH), ("meny", wintypes.LPCWSTR), ("namn", wintypes.LPCWSTR))


class _Data(ctypes.Structure):
    _fields_ = (("storlek", wintypes.DWORD), ("fonster", wintypes.HWND), ("id", wintypes.UINT),
                ("flaggor", wintypes.UINT), ("meddelande", wintypes.UINT), ("ikon", wintypes.HICON),
                ("tips", wintypes.WCHAR * 128), ("lage", wintypes.DWORD), ("mask", wintypes.DWORD),
                ("info", wintypes.WCHAR * 256), ("version", wintypes.UINT), ("rubrik", wintypes.WCHAR * 64),
                ("infoflaggor", wintypes.DWORD), ("guid", ctypes.c_byte * 16), ("ballong", wintypes.HICON))


for _namn, _arg, _svar in (
    ("DefWindowProcW", (wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM), _LRESULT),
    ("RegisterClassW", (ctypes.POINTER(_Klass),), wintypes.ATOM),
    ("CreateWindowExW", (wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD, ctypes.c_int, ctypes.c_int,
                         ctypes.c_int, ctypes.c_int, wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE,
                         wintypes.LPVOID), wintypes.HWND),
    ("CreateIcon", (wintypes.HINSTANCE, ctypes.c_int, ctypes.c_int, wintypes.BYTE, wintypes.BYTE, ctypes.c_char_p,
                    ctypes.c_char_p), wintypes.HICON),
    ("CreatePopupMenu", (), wintypes.HMENU),
    ("AppendMenuW", (wintypes.HMENU, wintypes.UINT, ctypes.c_size_t, wintypes.LPCWSTR), wintypes.BOOL),
    ("TrackPopupMenu", (wintypes.HMENU, wintypes.UINT, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.HWND,
                        wintypes.LPVOID), wintypes.BOOL),
    ("DestroyMenu", (wintypes.HMENU,), wintypes.BOOL),
    ("DestroyWindow", (wintypes.HWND,), wintypes.BOOL),
    ("SetForegroundWindow", (wintypes.HWND,), wintypes.BOOL),
    ("PostMessageW", (wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM), wintypes.BOOL),
    ("SetTimer", (wintypes.HWND, ctypes.c_size_t, wintypes.UINT, wintypes.LPVOID), ctypes.c_size_t),
    ("GetMessageW", (ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT), ctypes.c_int),
    ("DispatchMessageW", (ctypes.POINTER(wintypes.MSG),), _LRESULT),
    ("RegisterWindowMessageW", (wintypes.LPCWSTR,), wintypes.UINT),
    ("MessageBoxW", (wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.UINT), ctypes.c_int),
):
    getattr(user32, _namn).argtypes, getattr(user32, _namn).restype = _arg, _svar
shell32.Shell_NotifyIconW.argtypes = (wintypes.DWORD, ctypes.POINTER(_Data))
kernel32.GetModuleHandleW.argtypes, kernel32.GetModuleHandleW.restype = (wintypes.LPCWSTR,), wintypes.HMODULE


def _i_mikrofonen(x, y):
    """Sant om punkten (0..1) ligger i mikrofonens form."""
    if abs(x - 0.5) <= 0.14 and 0.24 <= y <= 0.5 or math.hypot(x - 0.5, y - 0.24) <= 0.14 \
            or math.hypot(x - 0.5, y - 0.5) <= 0.14:
        return True
    if y >= 0.48 and 0.22 <= math.hypot(x - 0.5, y - 0.48) <= 0.3:
        return True
    return abs(x - 0.5) <= 0.04 and 0.74 <= y <= 0.92 or abs(x - 0.5) <= 0.16 and 0.86 <= y <= 0.93


def rita(farg, struken=False):
    """Bildpunkterna (BGRA) för en mikrofon i vald färg."""
    ut, prov = bytearray(), (0.125, 0.375, 0.625, 0.875)
    for rad in range(_STORLEK):
        for kol in range(_STORLEK):
            traff = 0
            for dy in prov:
                for dx in prov:
                    x, y = (kol + dx) / _STORLEK, (rad + dy) / _STORLEK
                    streck = abs(x - y) if struken else 1
                    traff += streck < 0.05 or streck > 0.11 and _i_mikrofonen(x, y)
            r, g, b = farg
            ut += bytes((b, g, r, traff * 255 // 16))
    return bytes(ut)


def meddela(text, rubrik="Klockmick"):
    user32.MessageBoxW(None, text, rubrik, 0x40 | 0x10000)


class Ikon:
    """Kör i programmets huvudtråd. lage() ger (färg, struken, tips) och meny() ger rader av (text, bock, funktion)."""

    def __init__(self, lage, meny, vid_avslut):
        self.lage, self.meny, self.vid_avslut = lage, meny, vid_avslut
        self.ikoner, self.visat = {}, None
        self.proc = _Fonsterproc(self._hantera)   # måste leva så länge fönstret finns
        self.omstart = user32.RegisterWindowMessageW("TaskbarCreated")
        inst = kernel32.GetModuleHandleW(None)
        klass = _Klass(proc=self.proc, inst=inst, namn="KlockmickIkon")
        if not user32.RegisterClassW(ctypes.byref(klass)):
            raise ctypes.WinError(ctypes.get_last_error())
        self.h = user32.CreateWindowExW(0, "KlockmickIkon", "Klockmick", 0, 0, 0, 0, 0, None, None, inst, None)
        if not self.h:
            raise ctypes.WinError(ctypes.get_last_error())

    def _bild(self, farg, struken):
        if (farg, struken) not in self.ikoner:
            self.ikoner[farg, struken] = user32.CreateIcon(None, _STORLEK, _STORLEK, 1, 32,
                                                           bytes(_STORLEK * _STORLEK // 8), rita(farg, struken))
        return self.ikoner[farg, struken]

    def _visa(self):
        lage = self.lage()
        if lage == self.visat:
            return
        farg, struken, tips = lage
        d = _Data(fonster=self.h, id=1, flaggor=0x7, meddelande=_WM_IKON, ikon=self._bild(farg, struken), tips=tips[:127])
        d.storlek = ctypes.sizeof(d)
        # Efter inloggningen kan aktivitetsfältet dröja. Då försöker nästa varv igen.
        if shell32.Shell_NotifyIconW(1 if self.visat else 0, ctypes.byref(d)):
            self.visat = lage

    def _ta_bort(self):
        d = _Data(fonster=self.h, id=1)
        d.storlek = ctypes.sizeof(d)
        shell32.Shell_NotifyIconW(2, ctypes.byref(d))

    def _oppna_menyn(self):
        meny, funktioner = user32.CreatePopupMenu(), {}
        for i, (text, bock, funktion) in enumerate(self.meny(), 1):
            if text is None:
                user32.AppendMenuW(meny, 0x800, 0, None)
                continue
            user32.AppendMenuW(meny, (0x8 if bock else 0) | (0 if funktion else 0x1), i, text)
            funktioner[i] = funktion
        p = wintypes.POINT()
        user32.GetCursorPos(ctypes.byref(p))
        user32.SetForegroundWindow(self.h)   # annars stängs menyn inte när man klickar utanför
        val = user32.TrackPopupMenu(meny, 0x100 | 0x2 | 0x20, p.x, p.y, 0, self.h, None)
        user32.DestroyMenu(meny)
        if funktioner.get(val):
            funktioner[val]()

    def _hantera(self, h, typ, w, l):
        if typ == _WM_IKON and l in (_WM_LBUTTONUP, _WM_RBUTTONUP):
            self._oppna_menyn()
        elif typ == _WM_TIMER:
            self._visa()
        elif typ == self.omstart:   # Utforskaren har startat om och glömt ikonen
            self.visat = None
            self._visa()
        elif typ == _WM_CLOSE:
            user32.DestroyWindow(h)
        elif typ == _WM_ENDSESSION and w:
            self.vid_avslut()
        elif typ == _WM_DESTROY:
            self._ta_bort()
            user32.PostQuitMessage(0)
        else:
            return user32.DefWindowProcW(h, typ, w, l)
        return 0

    def stang(self):
        user32.PostMessageW(self.h, _WM_CLOSE, 0, 0)

    def kor(self):
        """Visar ikonen tills stang() anropas."""
        self._visa()
        user32.SetTimer(self.h, 1, 500, None)
        m = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(m), None, 0, 0) > 0:
            user32.DispatchMessageW(ctypes.byref(m))
