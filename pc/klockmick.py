"""Klockmick: använd Galaxy Watch som mikrofon för Wispr Flow.

    python klockmick.py               starta mottagaren
    python klockmick.py installera    installera appen på klockan och parkoppla
    python klockmick.py kontroll      kontrollera att allt är på plats
    python klockmick.py nät           godkänn nätet datorn är på just nu
    python klockmick.py glöm          ta bort parkoppling och nycklar
"""
import atexit
import queue
import ssl
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

if sys.platform != "win32" or sys.version_info < (3, 10):
    sys.exit("Klockmick kräver Windows 10/11 och Python 3.10 eller senare.")
for _ut in (sys.stdout, sys.stderr):
    if _ut is not None:
        _ut.reconfigure(encoding="utf-8", errors="replace")

import diktering  # noqa: E402
import identitet  # noqa: E402
import installera  # noqa: E402
import natverk  # noqa: E402
import win  # noqa: E402
from server import Server  # noqa: E402

_rader = queue.SimpleQueue()


def logg(text):
    """Köar raden. Markerad text i ett konsolfönster stoppar utskrifter, och det får inte stoppa en diktering."""
    _rader.put(time.strftime("[%H:%M:%S] ") + text)


def _skriv_rader():
    while True:
        print(_rader.get(), flush=True)


def valj_nat():
    """Det första godkända nätet datorn är på, eller None."""
    godkanda = identitet.godkanda_nat()
    return next((n for n in natverk.aktuella_nat() if n.avtryck in godkanda), None)


def vakta_natet(server, stampel):
    """Håller porten öppen bara på ett godkänt nät. Återvänder när parkopplingen har ändrats."""
    missar, forra = 0, "start"
    while identitet.stampel() == stampel:
        nat = valj_nat()
        if nat is None and server.nat is not None and missar < 1:
            missar += 1  # routern kan missa ett enstaka svar
        elif nat != server.nat or forra == "start":
            missar = 0
            if nat is None:
                server.stang()
                if forra is not None:
                    logg("Datorn är inte på ett godkänt nät. Porten är stängd.")
                    logg("Är du hemma? Kör: python klockmick.py nät")
            else:
                try:
                    server.oppna(nat)
                    logg("Lyssnar på %s, port %d. Håll in knappen på klockan och prata." % (nat.ip, server.port))
                except OSError as e:
                    logg("Porten gick inte att öppna (%s). Är Klockmick redan igång?" % e)
                    nat = "fel"
            forra = nat
        else:
            missar = 0
        time.sleep(5)


def starta():
    koder = win.wispr_kortkommando()
    try:
        dator = diktering.Dator(koder)
    except ValueError as e:
        sys.exit("Wisprs kortkommando kan inte användas: %s." % e)
    if identitet.stampel() is None:
        sys.exit("Ingen klocka är parkopplad. Kör: python klockmick.py installera")
    threading.Thread(target=_skriv_rader, name="logg", daemon=True).start()
    dikterare = diktering.Dikterare(dator, logg)
    atexit.register(dator.tangenter.slapp)
    win.vid_avslut(dator.tangenter.slapp)

    kabel = win.hitta_kabel()
    logg("Klockmick är igång. Wisprs kortkommando: %s" % win.kortkommando_text(koder))
    logg("Välj den här mikrofonen i Wispr: %s" % kabel[2] if kabel else
         "Ingen virtuell ljudkabel hittades. Installera VB-CABLE först.")
    try:
        while True:
            ta_emot(dikterare)
            logg("Parkopplingen har ändrats. Den gamla klockan gäller inte längre.")
            while identitet.stampel() is None:
                time.sleep(2)
    except KeyboardInterrupt:
        pass
    finally:
        dator.tangenter.slapp()


def ta_emot(dikterare):
    """Kör mottagaren med de nycklar som gäller nu, tills parkopplingen ändras."""
    stampel = identitet.stampel()
    try:
        server = Server(identitet.tls_server(), identitet.klocka_der(), identitet.soknyckel(), dikterare, logg,
                        identitet.PORT)
    except (identitet.EjParkopplad, FileNotFoundError, ssl.SSLError):
        if stampel and identitet.stampel() == stampel:
            raise  # nycklarna är trasiga, inte på väg att bytas
        return
    try:
        vakta_natet(server, stampel)
    finally:
        server.stang()


def kontroll():
    """Läser av läget utan att trycka på någon tangent eller spela något ljud."""
    kabel, nat, godkant = win.hitta_kabel(), natverk.aktuella_nat(), valj_nat()
    koder = win.wispr_kortkommando()
    ok_kommando = any(k in win.MODIFIERARE for k in koder) and all(win.tillaten_tangent(k) for k in koder)
    parkopplad = identitet.KLOCKA.exists()
    rader = [
        (win.wispr_igang(), "Wispr Flow är igång", "Wispr Flow är inte igång"),
        (ok_kommando, "Wisprs kortkommando: " + (win.kortkommando_text(koder) if ok_kommando else ""),
         "Wisprs kortkommando måste vara modifierare, eventuellt plus mellanslag eller F-tangent"),
        (kabel is not None, "Ljudkabel: %s" % (kabel and kabel[1]), "Ingen virtuell ljudkabel. Installera VB-CABLE"),
        (parkopplad, "Klockan är parkopplad", "Ingen klocka är parkopplad"),
        (godkant is not None, "Nätet är godkänt: %s" % (godkant and godkant.subnat),
         "Nätet är inte godkänt" if nat else "Ingen router hittades på något nät"),
    ]
    for ok, ja, nej in rader:
        print(("  OK   " if ok else "  FEL  ") + (ja if ok else nej))
    if parkopplad:
        print("  Klockans fingeravtryck: " + identitet.fingeravtryck(identitet.klocka_der()))
    return 0 if all(r[0] for r in rader) else 1


def main(argv):
    val = argv[0].lower() if argv else "starta"
    if len(argv) > 1 or val not in ("starta", "installera", "kontroll", "nät", "nat", "glöm", "glom"):
        print(__doc__)
        return 2
    if val == "starta":
        starta()
    elif val == "installera":
        installera.kor()
    elif val == "kontroll":
        return kontroll()
    elif val in ("nät", "nat"):
        installera.fraga_om_nat()
    else:
        identitet.glom()
        print("Parkopplingen och nycklarna är borttagna. Avinstallera också Klockmick på klockan.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
