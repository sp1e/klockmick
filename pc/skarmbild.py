"""Skärmbild av den skärm där det aktiva fönstret ligger, som PNG i minnet. Bara standardbiblioteket."""
import ctypes
import struct
import zlib
from ctypes import wintypes

import win

MAX_BYTE = 5 * 1024 * 1024      # HK-47 tar emot sex megabyte
KANTER = (2560, 1600, 1000)     # längsta sidan i bildpunkter; nästa prövas när bilden blir för stor

user32 = ctypes.WinDLL("user32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
_H, _I = wintypes.HANDLE, ctypes.c_int
_SRCCOPY, _HALFTONE = 0x00CC0020, 4
_PER_SKARM = ctypes.c_void_p(-4)   # riktiga bildpunkter på varje skärm, oavsett förstoring


class _Skarm(ctypes.Structure):
    _fields_ = (("storlek", wintypes.DWORD), ("yta", wintypes.RECT), ("arbetsyta", wintypes.RECT),
                ("flaggor", wintypes.DWORD))


class _Bildhuvud(ctypes.Structure):
    _fields_ = (("storlek", wintypes.DWORD), ("bredd", wintypes.LONG), ("hojd", wintypes.LONG), ("plan", wintypes.WORD),
                ("bitar", wintypes.WORD), ("packning", wintypes.DWORD), ("byte", wintypes.DWORD), ("xm", wintypes.LONG),
                ("ym", wintypes.LONG), ("farger", wintypes.DWORD), ("viktiga", wintypes.DWORD), ("palett", wintypes.DWORD))


for _dll, _namn, _svar, _arg in (
    (user32, "GetForegroundWindow", wintypes.HWND, ()),
    (user32, "MonitorFromWindow", _H, (wintypes.HWND, wintypes.DWORD)),
    (user32, "GetMonitorInfoW", wintypes.BOOL, (_H, ctypes.POINTER(_Skarm))),
    (user32, "SetThreadDpiAwarenessContext", ctypes.c_void_p, (ctypes.c_void_p,)),
    (user32, "GetDC", _H, (wintypes.HWND,)),
    (user32, "ReleaseDC", _I, (wintypes.HWND, _H)),
    (gdi32, "CreateCompatibleDC", _H, (_H,)),
    (gdi32, "CreateCompatibleBitmap", _H, (_H, _I, _I)),
    (gdi32, "SelectObject", _H, (_H, _H)),
    (gdi32, "SetStretchBltMode", _I, (_H, _I)),
    (gdi32, "SetBrushOrgEx", wintypes.BOOL, (_H, _I, _I, ctypes.c_void_p)),
    (gdi32, "StretchBlt", wintypes.BOOL, (_H, _I, _I, _I, _I, _H, _I, _I, _I, _I, wintypes.DWORD)),
    (gdi32, "GetDIBits", _I, (_H, _H, wintypes.UINT, wintypes.UINT, ctypes.c_void_p, ctypes.POINTER(_Bildhuvud),
                              wintypes.UINT)),
    (gdi32, "DeleteObject", wintypes.BOOL, (_H,)),
    (gdi32, "DeleteDC", wintypes.BOOL, (_H,)),
):
    _f = getattr(_dll, _namn)
    _f.restype, _f.argtypes = _svar, _arg


def ta():
    """PNG med skärmen där det aktiva fönstret ligger. WinFel när skärmen är låst eller inte går att läsa."""
    if win.skarmen_last():
        raise win.WinFel("skärmen är låst")
    fore = user32.SetThreadDpiAwarenessContext(_PER_SKARM)
    try:
        yta = _aktiv_skarm()
        for kant in KANTER:
            data = png(*_las(yta, kant))
            if len(data) <= MAX_BYTE:
                return data
        raise win.WinFel("skärmbilden blev för stor")
    finally:
        if fore:
            user32.SetThreadDpiAwarenessContext(fore)


def _aktiv_skarm():
    """(x, y, bredd, höjd). Utan aktivt fönster gäller huvudskärmen."""
    info = _Skarm()
    info.storlek = ctypes.sizeof(info)
    if not user32.GetMonitorInfoW(user32.MonitorFromWindow(user32.GetForegroundWindow(), 1), ctypes.byref(info)):
        raise win.WinFel("ingen skärm hittades")
    y = info.yta
    return y.left, y.top, y.right - y.left, y.bottom - y.top


def passa(bredd, hojd, kant):
    """Måtten som ryms inom kant med samma proportioner. Förstorar aldrig."""
    langst = max(bredd, hojd)
    if langst <= kant:
        return bredd, hojd
    return max(1, bredd * kant // langst), max(1, hojd * kant // langst)


def _las(yta, kant):
    """(bredd, höjd, bildpunkter) i Windows ordning: blå, grön, röd, och rader som är jämna fyra byte."""
    x, y, b, h = yta
    nb, nh = passa(b, h, kant)
    dc = user32.GetDC(None)
    minne = gdi32.CreateCompatibleDC(dc)
    bild = gdi32.CreateCompatibleBitmap(dc, nb, nh)
    try:
        if not (dc and minne and bild):
            raise win.WinFel("skärmen gick inte att läsa")
        gammal = gdi32.SelectObject(minne, bild)
        gdi32.SetStretchBltMode(minne, _HALFTONE)
        gdi32.SetBrushOrgEx(minne, 0, 0, None)
        ok = gdi32.StretchBlt(minne, 0, 0, nb, nh, dc, x, y, b, h, _SRCCOPY)
        gdi32.SelectObject(minne, gammal)
        if not ok:
            raise win.WinFel("skärmen gick inte att läsa")
        huvud = _Bildhuvud(40, nb, -nh, 1, 24)   # negativ höjd: översta raden först
        data = ctypes.create_string_buffer(radlangd(nb) * nh)
        if gdi32.GetDIBits(dc, bild, 0, nh, data, ctypes.byref(huvud), 0) != nh:
            raise win.WinFel("skärmbilden gick inte att läsa")
        return nb, nh, data.raw
    finally:
        gdi32.DeleteObject(bild)
        gdi32.DeleteDC(minne)
        user32.ReleaseDC(None, dc)


def radlangd(bredd):
    return (bredd * 3 + 3) & ~3


def png(bredd, hojd, bgr):
    rgb = bytearray(bgr)
    steg = radlangd(bredd)
    ut = zlib.compressobj(6)
    delar = []
    for i in range(hojd):
        rad = rgb[i * steg:i * steg + bredd * 3]
        rad[0::3], rad[2::3] = rad[2::3], rad[0::3]
        delar.append(ut.compress(b"\0" + rad))
    delar.append(ut.flush())
    huvud = struct.pack(">IIBBBBB", bredd, hojd, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + _bit(b"IHDR", huvud) + _bit(b"IDAT", b"".join(delar)) + _bit(b"IEND", b"")


def _bit(namn, data):
    return struct.pack(">I", len(data)) + namn + data + struct.pack(">I", zlib.crc32(namn + data))
