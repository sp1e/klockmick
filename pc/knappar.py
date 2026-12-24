"""Egna knappar: upp till sex knappar på klockan som trycker ett kortkommando eller öppnar något på datorn.

Knapparna står i ~/.klockmick/knappar.json och läses om när filen sparas, utan omstart. Klockan får bara veta vad
knapparna heter och skickar bara knappens nummer. Vad en knapp gör bestäms av filen på datorn.

    python klockmick.py knappar    visa knapparna, och skapa filen med exempel första gången

En knapp har ett namn på högst tio tecken och gör en av två saker:

    {"namn": "Skrivbord", "tangenter": "win+d"}
    {"namn": "Kalkylator", "öppna": "calc.exe"}
    {"namn": "Rapport", "öppna": "C:\\Program\\app.exe", "argument": ["--rapport"]}
    {"namn": "Claude", "växla till": "claude.exe", "öppna": "claude-desktop.exe"}
    {"namn": "Skärmklipp", "tangenter": "lightshot"}
    {"namn": "Notetaker", "tangenter": "notetaker"}

Växla till tar fram programmets fönster om det är öppet. Annars öppnas det som står i öppna. Lightshot och
notetaker trycker det kortkommando som är inställt i Lightshot och för Notetaker i Wispr Flow.

Tangenter: ctrl, shift, alt, win, a-z, 0-9, f1-f24, enter, esc, tab, mellanslag, backspace, delete, insert, home, end,
pgup, pgdn, vänster, höger, upp, ner, spela, nästa, förra, ljud av, volym upp, volym ner. En bokstav eller siffra
kräver ctrl, alt eller win, så att en knapp aldrig skriver text. Öppna tar ett program, en fil, en mapp eller en
adress som börjar med http:// eller https://.
"""
import json
import os
import subprocess
import threading
import time
from collections import namedtuple
from pathlib import Path
from urllib.parse import urlsplit

import identitet
import program
import win

FIL = identitet.MAPP / "knappar.json"
MAX_KNAPPAR = 6
MAX_NAMN = 10         # tecken; mer ryms inte på klockans knapp
MAX_ARGUMENT = 8
MAX_TECKEN = 400      # längsta sökväg, adress eller argument
PAUS = 0.012          # mellan tangenterna, samma som för Wisprs kortkommando
FALT = {"namn", "tangenter", "öppna", "oppna", "argument", "växla till", "vaxla till"}
# Skrivs i stället för tangenter. Kortkommandot läses ur programmets egna inställningar vid trycket.
LASTA = {"lightshot": "startar ett klipp i Lightshot", "notetaker": "startar Notetaker i Wispr Flow"}

# namn: det klockan visar. koder: tangenterna. mal och argument: det som öppnas. gor: beskrivningen i kommandot.
# fonster: programmet som tas fram om det redan är öppet, i stället för att mal öppnas.
Knapp = namedtuple("Knapp", "namn koder mal argument gor fonster", defaults=("",))

MALL = [
    {"namn": "Skrivbord", "tangenter": "win+d"},
    {"namn": "Spela", "tangenter": "spela"},
    {"namn": "Nästa", "tangenter": "nästa"},
    {"namn": "Ljud av", "tangenter": "ljud av"},
    {"namn": "Skärmklipp", "tangenter": "win+shift+s"},
    {"namn": "Kalkylator", "öppna": "calc.exe"},
]

_VIK = str.maketrans("åäö", "aao")
_STYR = {"ctrl": 0xA2, "control": 0xA2, "alt": 0xA4, "win": 0x5B}   # med en av dem skrivs ingen bokstav
_SKIFT = {"shift": 0xA0, "skift": 0xA0}
_FRIA = {"enter": 0x0D, "esc": 0x1B, "escape": 0x1B, "tab": 0x09, "mellanslag": 0x20, "space": 0x20,
         "backspace": 0x08, "delete": 0x2E, "del": 0x2E, "insert": 0x2D, "home": 0x24, "end": 0x23, "pgup": 0x21,
         "pgdn": 0x22, "vanster": 0x25, "upp": 0x26, "hoger": 0x27, "ner": 0x28, "spela": 0xB3, "nasta": 0xB0,
         "forra": 0xB1, "ljud av": 0xAD, "volym upp": 0xAF, "volym ner": 0xAE}


class Knappfel(Exception):
    """Knappen går inte att använda. Texten går att visa."""


def _tangent(namn):
    """(kod, fri). En fri tangent får tryckas utan ctrl, alt eller win."""
    vikt = namn.translate(_VIK)
    if vikt in _FRIA:
        return _FRIA[vikt], True
    if namn[:1] == "f" and namn[1:].isascii() and namn[1:].isdecimal() and 1 <= int(namn[1:]) <= 24:
        return 0x6F + int(namn[1:]), True
    if len(namn) == 1 and namn.isascii() and namn.isalnum():
        return ord(namn.upper()), False
    raise Knappfel("okänd tangent: %s" % (namn or "(tom)"))


def tolka_tangenter(text):
    """Tangentkoderna i ett kortkommando som "ctrl+shift+m". Knappfel när det inte går att använda."""
    styr, skift, ovriga = [], [], []
    for namn in (" ".join(d.split()).lower() for d in text.split("+")):
        if namn in _STYR:
            styr.append(_STYR[namn])
        elif namn in _SKIFT:
            skift.append(_SKIFT[namn])
        else:
            ovriga.append(_tangent(namn))
    koder = styr + skift + [kod for kod, _ in ovriga]
    if len(ovriga) > 1:
        raise Knappfel("ett kortkommando har högst en tangent utöver ctrl, shift, alt och win")
    if len(set(koder)) != len(koder):
        raise Knappfel("samma tangent står två gånger")
    if ovriga and not ovriga[0][1] and not styr:
        raise Knappfel("en bokstav eller siffra kräver ctrl, alt eller win, annars skrivs den som text")
    if {0xA2, 0xA4, 0x2E} <= set(koder):
        raise Knappfel("Windows tar aldrig emot ctrl+alt+delete från ett program")
    return koder


def tryck_tangenter(koder, skicka=win.skicka_tangent):
    """Trycker ned tangenterna i ordning och släpper dem i omvänd ordning. Ingen tangent lämnas nere."""
    nere = []
    try:
        for vk in koder:
            nere.append(vk)   # noteras före anropet: hellre ett släpp för mycket än en tangent som fastnar
            skicka(vk, False)
            time.sleep(PAUS)
    finally:
        for vk in reversed(nere):
            for _ in range(3):
                try:
                    skicka(vk, True)
                    break
                except win.WinFel:
                    time.sleep(0.02)


def _adress(mal):
    try:
        delar = urlsplit(mal)
    except ValueError as e:
        raise Knappfel("adressen %s är felskriven" % mal) from e
    return delar.scheme in ("http", "https") and bool(delar.netloc)


def _sokvag(mal):
    """Hela sökvägen, eller filnamnet på ett program. Rör aldrig disken: en nätmapp kan låta vänta på sig."""
    try:
        p = Path(mal).expanduser()
    except RuntimeError as e:
        raise Knappfel("hittar inte hemmappen i %s" % mal) from e
    if p.is_absolute():
        return p
    if p.name != mal:
        raise Knappfel("ange hela sökvägen till %s" % mal)
    return p if p.suffix else Path(mal + ".exe")


def hitta(mal):
    """Filen, mappen eller programmet som ska öppnas. Den aktuella mappen genomsöks aldrig."""
    namn = _sokvag(mal)
    if namn.is_absolute():
        if os.path.exists(namn):
            return namn
        raise Knappfel("%s finns inte" % mal)
    for mapp in (Path(m) for m in os.environ.get("PATH", "").split(os.pathsep) if m):
        if mapp.is_absolute() and os.path.isfile(mapp / namn):
            return mapp / namn
    raise Knappfel("hittar inte programmet %s, ange hela sökvägen" % mal)


def oppna(mal, argument=()):
    """Öppnar adressen, filen eller programmet. Går aldrig genom ett skal, så inget i filen tolkas som kommandon."""
    if _adress(mal):
        os.startfile(mal)
        return
    fil = hitta(mal)
    if argument:
        subprocess.Popen([str(fil), *argument], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL)
    else:
        os.startfile(fil)


def _kontrollera_mal(mal, argument):
    if not isinstance(mal, str) or not 0 < len(mal) <= MAX_TECKEN:
        raise Knappfel("öppna ska vara ett program, en fil, en mapp eller en webbadress")
    if (not isinstance(argument, list) or len(argument) > MAX_ARGUMENT
            or not all(isinstance(a, str) and len(a) <= MAX_TECKEN for a in argument)):
        raise Knappfel("argument ska vara en lista med högst %d texter" % MAX_ARGUMENT)
    if _adress(mal):
        if argument:
            raise Knappfel("en webbadress tar inga argument")
    elif "://" in mal:
        raise Knappfel("bara adresser som börjar med http:// eller https:// går att öppna")
    else:
        fil = _sokvag(mal)
        if argument and fil.suffix.lower() != ".exe":
            raise Knappfel("argument går bara att ge till ett program (.exe)")


def _kontrollera_fonster(exe, mal):
    if exe is None:
        return
    if not isinstance(exe, str) or len(exe) > MAX_TECKEN or not exe.lower().endswith(".exe") or Path(exe).name != exe:
        raise Knappfel("växla till ska vara programmets filnamn, som claude.exe")
    if mal is None or _adress(mal):
        raise Knappfel("växla till kräver ett program i öppna, som startas när det inte är igång")


def _tolka(post):
    """En knapp ur filen. Knappfel när den inte går att använda."""
    if not isinstance(post, dict):
        raise Knappfel("ska ha formen {\"namn\": ..., \"tangenter\": ...}")
    if set(post) - FALT:
        raise Knappfel("okänt fält: %s" % ", ".join(sorted(set(post) - FALT)))
    namn = post.get("namn")
    if not isinstance(namn, str) or not 1 <= len(namn.strip()) <= MAX_NAMN or not namn.isprintable():
        raise Knappfel("namnet ska vara 1-%d tecken" % MAX_NAMN)
    tangenter, mal, argument = post.get("tangenter"), post.get("öppna", post.get("oppna")), post.get("argument", [])
    if (tangenter is None) == (mal is None):
        raise Knappfel("ange antingen tangenter eller öppna")
    exe = post.get("växla till", post.get("vaxla till"))
    if tangenter is None:
        _kontrollera_mal(mal, argument)
        _kontrollera_fonster(exe, mal)
        gor = "öppnar " + " ".join([mal, *argument])
        return Knapp(namn.strip(), None, mal, tuple(argument), "växlar till %s eller %s" % (exe, gor) if exe else gor,
                     exe or "")
    _kontrollera_fonster(exe, None)
    if not isinstance(tangenter, str) or argument:
        raise Knappfel("tangenter ska vara en text som \"win+d\", utan argument")
    last = tangenter.strip().lower()
    if last in LASTA:
        return Knapp(namn.strip(), last, None, (), LASTA[last])
    return Knapp(namn.strip(), tuple(tolka_tangenter(tangenter)), None, (), "trycker " + tangenter)


def las(fil=None):
    """(knapparna, felen). En knapp med fel hoppas över och de andra gäller. OSError när filen inte går att läsa."""
    fil = fil or FIL
    try:
        poster = json.loads(fil.read_text("utf-8-sig"))
    except FileNotFoundError:
        return [], []
    except ValueError as e:
        return [], ["%s går inte att läsa: %s" % (fil.name, e)]
    if not isinstance(poster, list):
        return [], ["%s ska innehålla en lista med knappar inom [ och ]" % fil.name]
    knappar, fel = [], []
    for nr, post in enumerate(poster, 1):
        try:
            knapp = _tolka(post)
            if any(k.namn == knapp.namn for k in knappar):
                raise Knappfel("namnet %s finns redan" % knapp.namn)
            if len(knappar) == MAX_KNAPPAR:
                raise Knappfel("klockan visar högst %d knappar" % MAX_KNAPPAR)
        except Knappfel as e:
            fel.append("Knapp %d: %s" % (nr, e))
        else:
            knappar.append(knapp)
    return knappar, fel


def kontrollera(fil=None):
    """Som las, men letar också efter det som ska öppnas. För kommandona, där det får ta tid."""
    fil = fil or FIL
    try:
        knappar, fel = las(fil)
    except OSError as e:
        return [], ["%s går inte att läsa: %s" % (fil.name, e)]
    for knapp in knappar:
        try:
            if knapp.mal and not _adress(knapp.mal):
                hitta(knapp.mal)
        except Knappfel as e:
            fel.append("%s: %s" % (knapp.namn, e))
    return knappar, fel


class Knappar:
    """Knapparna i filen. Filen läses om när den har sparats, så nya knappar gäller utan omstart."""

    def __init__(self, fil=None, skicka=win.skicka_tangent, starta=oppna, logg=lambda text: None,
                 vaxla=program.vaxla, lightshot=program.lightshot, notetaker=program.notetaker):
        self.fil, self._skicka, self._starta, self.logg = fil or FIL, skicka, starta, logg
        self._vaxla, self._lasta = vaxla, {"lightshot": lightshot, "notetaker": notetaker}
        self._las, self._stampel, self._last, self._knappar = threading.Lock(), False, False, []

    def _stampla(self):
        try:
            s = self.fil.stat()
        except OSError:
            return None
        return s.st_mtime_ns, s.st_size

    def knappar(self):
        with self._las:
            stampel = self._stampla()
            if stampel != self._stampel:
                self._las_om(stampel)
            return list(self._knappar)

    def _las_om(self, stampel):
        try:
            self._knappar, fel = las(self.fil)
        except OSError as e:   # ett annat program håller filen: de gamla knapparna gäller tills den går att läsa
            fel = [] if stampel == self._last else ["%s går inte att läsa just nu: %s" % (self.fil.name, e)]
            self._last = stampel
        else:
            self._stampel, self._last = stampel, False
        for rad in fel:
            self.logg("Egna knappar: %s" % rad)

    def namn(self):
        return [k.namn for k in self.knappar()]

    def tryck(self, knapp, hinder=lambda: None):
        """Gör det knappen ska göra. WinFel, OSError, Knappfel eller Programfel när det inte går.

        hinder frågas precis före tangenterna, för Lightshot kan ha behövt flera sekunder på sig att starta.
        Finns ett hinder trycks inget, och det returneras.
        """
        if knapp.koder:
            koder = self._lasta[knapp.koder]() if knapp.koder in LASTA else knapp.koder
            stopp = hinder()
            if stopp is not None:
                return stopp
            tryck_tangenter(koder, self._skicka)
        elif not (knapp.fonster and self._vaxla(knapp.fonster)):
            self._starta(knapp.mal, knapp.argument)
        return None


def skapa_mall():
    """Skriver filen med exempel, om den inte finns. Sant när den skapades."""
    if FIL.exists():
        return False
    identitet.skriv(FIL, (json.dumps(MALL, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
    return True


def oppna_filen():
    """Öppnar knappfilen i Anteckningar. Första gången skapas den med exempel."""
    skapa_mall()
    subprocess.Popen([str(Path(os.environ.get("SystemRoot", r"C:\Windows")) / "notepad.exe"), str(FIL)])


def kor():
    """Kommandot knappar. Returnerar felkoden."""
    ny = skapa_mall()
    knappar, fel = kontrollera()
    print(("Skapade %s med exempel." if ny else "Knapparna står i %s") % FIL)
    for nr, knapp in enumerate(knappar, 1):
        print("  %d  %-*s  %s" % (nr, MAX_NAMN, knapp.namn, knapp.gor))
    for rad in fel:
        print("  FEL  %s" % rad)
    print("Ändra filen och spara. Klockan får de nya knapparna inom ett par sekunder, utan omstart.")
    return 1 if fel else 0
