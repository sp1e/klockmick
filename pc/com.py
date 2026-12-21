"""Litet stöd för Windows COM-objekt via ctypes, så att Klockmick klarar sig utan extra paket."""
import ctypes
import threading
import uuid
from ctypes import wintypes

ole32 = ctypes.OleDLL("ole32")
ole32.CoTaskMemFree.argtypes = (ctypes.c_void_p,)
ole32.CoTaskMemFree.restype = None
_trad = threading.local()


def guid(text):
    return (ctypes.c_byte * 16).from_buffer_copy(uuid.UUID(text).bytes_le)


def starta():
    """COM måste startas en gång i varje tråd som använder det."""
    if not getattr(_trad, "igang", False):
        try:
            ole32.CoInitializeEx(None, 0)
        except OSError as e:
            if e.winerror != -2147417850:   # tråden har redan startat COM på ett annat sätt, och det duger
                raise
        _trad.igang = True


class Objekt:
    """En COM-pekare som släpps när Python inte längre använder den."""

    def __init__(self):
        self.p = ctypes.c_void_p()

    def anropa(self, plats, typer, *arg):
        tabell = ctypes.cast(ctypes.cast(self.p, ctypes.POINTER(ctypes.c_void_p))[0], ctypes.POINTER(ctypes.c_void_p))
        return ctypes.WINFUNCTYPE(ctypes.HRESULT, ctypes.c_void_p, *typer)(tabell[plats])(self.p, *arg)

    def hamta(self, plats, typer, *arg):
        """Anropar en metod vars sista argument lämnar tillbaka ett nytt objekt."""
        ut = Objekt()
        self.anropa(plats, (*typer, ctypes.POINTER(ctypes.c_void_p)), *arg, ctypes.byref(ut.p))
        return ut

    def som(self, iid):
        return self.hamta(0, (ctypes.c_void_p,), ctypes.byref(guid(iid)))

    def __del__(self):
        if self.p:
            tabell = ctypes.cast(ctypes.cast(self.p, ctypes.POINTER(ctypes.c_void_p))[0],
                                 ctypes.POINTER(ctypes.c_void_p))
            ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(tabell[2])(self.p)
            self.p = ctypes.c_void_p()


def skapa(clsid, iid):
    starta()
    ut = Objekt()
    ole32.CoCreateInstance(ctypes.byref(guid(clsid)), None, wintypes.DWORD(1), ctypes.byref(guid(iid)),
                           ctypes.byref(ut.p))
    return ut


def text(pekare):
    """Texten på en adress som Windows har reserverat. Minnet lämnas tillbaka."""
    try:
        return ctypes.wstring_at(pekare.value) if pekare.value else ""
    finally:
        ole32.CoTaskMemFree(pekare)
