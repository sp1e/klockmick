"""Genvägen i Autostart som startar mottagaren utan fönster när du loggar in."""
import ctypes
import sys
from ctypes import wintypes
from pathlib import Path

import com

PROGRAM = Path(__file__).resolve().parent / "klockmick.py"


def genvag():
    buf = ctypes.create_unicode_buffer(260)
    if ctypes.windll.shell32.SHGetFolderPathW(None, 0x7, None, 0, buf):
        raise OSError("mappen Autostart hittades inte")
    return Path(buf.value) / "Klockmick.lnk"


def pythonw():
    fil = Path(sys.base_prefix) / "pythonw.exe"
    return fil if fil.is_file() else Path(sys.executable).with_name("pythonw.exe")


def pa():
    return genvag().is_file()


def satt(pa_):
    if not pa_:
        genvag().unlink(missing_ok=True)
        return
    lank = com.skapa("00021401-0000-0000-C000-000000000046", "000214F9-0000-0000-C000-000000000046")
    lank.anropa(20, (wintypes.LPCWSTR,), str(pythonw()))
    lank.anropa(11, (wintypes.LPCWSTR,), '-I "%s" bakgrund' % PROGRAM)
    lank.anropa(9, (wintypes.LPCWSTR,), str(PROGRAM.parent))
    lank.anropa(7, (wintypes.LPCWSTR,), "Klockmick tar emot klockan")
    lank.som("0000010b-0000-0000-C000-000000000046").anropa(6, (wintypes.LPCWSTR, wintypes.BOOL), str(genvag()), True)
