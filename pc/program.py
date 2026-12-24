"""Hjälp till de egna knapparna: tar fram ett öppet program och läser Lightshots och Wispr Notetakers kortkommandon."""
import ctypes
import os
import time
import winreg
from ctypes import wintypes
from pathlib import Path

import win

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_dwmapi = ctypes.WinDLL("dwmapi")
_RAKNA = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
for _namn, _svar, _arg in (
        ("EnumWindows", wintypes.BOOL, (_RAKNA, wintypes.LPARAM)),
        ("IsWindowVisible", wintypes.BOOL, (wintypes.HWND,)), ("IsIconic", wintypes.BOOL, (wintypes.HWND,)),
        ("GetWindowTextLengthW", ctypes.c_int, (wintypes.HWND,)),
        ("GetWindowLongW", wintypes.LONG, (wintypes.HWND, ctypes.c_int)),
        ("GetWindow", wintypes.HWND, (wintypes.HWND, wintypes.UINT)),
        ("GetWindowThreadProcessId", wintypes.DWORD, (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))),
        ("ShowWindowAsync", wintypes.BOOL, (wintypes.HWND, ctypes.c_int)),
        ("SetForegroundWindow", wintypes.BOOL, (wintypes.HWND,)), ("GetForegroundWindow", wintypes.HWND, ()),
        ("GetAncestor", wintypes.HWND, (wintypes.HWND, wintypes.UINT)),
        ("RegisterHotKey", wintypes.BOOL, (wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT)),
        ("UnregisterHotKey", wintypes.BOOL, (wintypes.HWND, ctypes.c_int))):
    _f = getattr(_user32, _namn)
    _f.restype, _f.argtypes = _svar, _arg
_dwmapi.DwmGetWindowAttribute.argtypes = (wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD)
win.kernel32.QueryFullProcessImageNameW.argtypes = (wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                                    ctypes.POINTER(wintypes.DWORD))

FRAM_SEK = 1.0                      # så länge får fönstret på sig att komma fram
LIGHTSHOT = r"Software\SkillBrains\Lightshot"
LIGHTSHOT_EXE = Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / r"Skillbrains\lightshot\Lightshot.exe"
LIGHTSHOT_START_SEK = 8.0
_UPPTAGET = 1409                    # ERROR_HOTKEY_ALREADY_REGISTERED
_MODIFIERARE = ((2, 0xA2), (1, 0xA4), (4, 0xA0), (8, 0x5B))   # ctrl, alt, shift, win enligt RegisterHotKey


class Programfel(Exception):
    """Programmet gick inte att använda. Texten går att visa."""


# ---- växla till ett öppet program
def _exe(hwnd):
    """Filnamnet på programmet som äger fönstret, med små bokstäver. Tomt när Windows inte lämnar ut det."""
    pid = wintypes.DWORD()
    _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    process = win.kernel32.OpenProcess(0x1000, False, pid.value)
    if not process:
        return ""
    try:
        text, langd = ctypes.create_unicode_buffer(1024), wintypes.DWORD(1024)
        if not win.kernel32.QueryFullProcessImageNameW(process, 0, text, ctypes.byref(langd)):
            return ""
        return text.value.rsplit("\\", 1)[-1].lower()
    finally:
        win.kernel32.CloseHandle(process)


def hitta_fonster(exe):
    """Programmets översta vanliga fönster, eller None. Ett fönster som Windows döljer väljs bara om inget annat finns."""
    synliga, dolda = [], []

    def titta(hwnd, _):
        if (_user32.IsWindowVisible(hwnd) and _user32.GetWindowTextLengthW(hwnd) and not _user32.GetWindow(hwnd, 4)
                and not _user32.GetWindowLongW(hwnd, -20) & 0x80 and _exe(hwnd) == exe.lower()):
            dold = wintypes.DWORD()
            _dwmapi.DwmGetWindowAttribute(hwnd, 14, ctypes.byref(dold), 4)
            (dolda if dold.value else synliga).append(hwnd)
        return True
    _user32.EnumWindows(_RAKNA(titta), 0)
    return (synliga + dolda or [None])[0]


def _far_byta_fonster():
    """Windows låter bara det program som senast gav indata byta fönster. En musrörelse på noll steg räcker."""
    tom = win._Input()   # typ 0 är musen, och alla fält är noll: pekaren rör sig inte och inget klickas
    win.user32.SendInput(1, ctypes.byref(tom), ctypes.sizeof(tom))


def vaxla(exe):
    """Tar fram programmets fönster. Falskt när det inte har något, Programfel när Windows säger nej."""
    hwnd = hitta_fonster(exe)
    if hwnd is None:
        return False
    if _user32.IsIconic(hwnd):
        _user32.ShowWindowAsync(hwnd, 9)
    slut = time.monotonic() + FRAM_SEK
    while _user32.GetAncestor(_user32.GetForegroundWindow(), 3) != hwnd:   # en egen dialogruta leder till fönstret
        if time.monotonic() > slut:
            raise Programfel("Windows lät inte %s komma fram" % exe)
        _far_byta_fonster()
        _user32.SetForegroundWindow(hwnd)
        time.sleep(0.05)
    return True


# ---- Lightshot
def _installt():
    """(flaggor, tangentkod) för det kortkommando som är inställt i Lightshot."""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, LIGHTSHOT) as nyckel:
            pa, flaggor, vk = (winreg.QueryValueEx(nyckel, "Hotkey_main_" + n)[0] for n in ("enabled", "mod", "vk"))
    except OSError as e:
        raise Programfel("Lightshot är inte installerat") from e
    if not pa or not isinstance(vk, int) or not 0 < vk < 255 or not isinstance(flaggor, int):
        raise Programfel("kortkommandot är avstängt i Lightshots inställningar")
    return flaggor, vk


def _lyssnas_pa(flaggor, vk):
    """Sant när något program har registrerat kortkommandot. Annars skulle tangenten skriva ett tecken."""
    if _user32.RegisterHotKey(None, 1, flaggor, vk):
        _user32.UnregisterHotKey(None, 1)
        return False
    return ctypes.get_last_error() == _UPPTAGET


def lightshot():
    """Tangentkoderna som får Lightshot att börja klippa. Startar Lightshot om det inte är igång."""
    flaggor, vk = _installt()
    if not _lyssnas_pa(flaggor, vk):
        if not LIGHTSHOT_EXE.is_file():
            raise Programfel("Lightshot är inte igång och finns inte i %s" % LIGHTSHOT_EXE.parent)
        os.startfile(LIGHTSHOT_EXE)
        slut = time.monotonic() + LIGHTSHOT_START_SEK
        while not _lyssnas_pa(flaggor, vk):
            if time.monotonic() > slut:
                raise Programfel("Lightshot startade inte")
            time.sleep(0.5)
    return [kod for flagga, kod in _MODIFIERARE if flaggor & flagga] + [vk]


# ---- Wispr Notetaker
def notetaker():
    """Tangentkoderna som får Wispr att starta Notetaker, med Win först så att den släpps sist och Start inte öppnas."""
    if not win.wispr_igang():
        raise Programfel("Wispr Flow är inte igång")
    try:
        koder = win.notetaker_kortkommando()
    except (OSError, ValueError) as e:
        raise Programfel("Wisprs inställningar går inte att läsa") from e
    if not koder:
        raise Programfel("Notetaker har inget kortkommando i Wispr")
    if not set(koder) & (win.MODIFIERARE - {0xA0, 0xA1}):   # utan ctrl, alt eller win skulle tangenten skriva text
        raise Programfel("Notetakers kortkommando i Wispr saknar ctrl, alt och win")
    return sorted(koder, key=lambda vk: (vk not in win.WIN, vk not in win.MODIFIERARE))
