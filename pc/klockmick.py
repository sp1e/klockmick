"""Klockmick: använd Galaxy Watch som mikrofon för Wispr Flow.

    python klockmick.py               starta mottagaren i fönstret
    pythonw klockmick.py bakgrund     starta den som en ikon i aktivitetsfältet
    python klockmick.py installera    installera appen på klockan och parkoppla
    python klockmick.py autostart     starta med Windows (autostart av: sluta med det)
    python klockmick.py kontroll      kontrollera att allt är på plats
    python klockmick.py nät           godkänn nätet datorn är på just nu
    python klockmick.py ljud          hämta HK-47:s repliker ur ditt eget spel, som fasta ljud på klockan
    python klockmick.py knappar       visa klockans egna knappar, och skapa filen med exempel första gången
    python klockmick.py glöm          ta bort parkoppling och nycklar
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

if sys.platform != "win32" or sys.version_info < (3, 10):
    sys.exit("Klockmick kräver Windows 10/11 och Python 3.10 eller senare.")
for _ut in (sys.stdout, sys.stderr):
    if _ut is not None:
        _ut.reconfigure(encoding="utf-8", errors="replace")

import autostart  # noqa: E402
import identitet  # noqa: E402
import installera  # noqa: E402
import klipp  # noqa: E402
import knappar  # noqa: E402
import mikrofon  # noqa: E402
import mottagare  # noqa: E402
import natverk  # noqa: E402
import win  # noqa: E402


def kontroll():
    """Läser av läget utan att trycka på någon tangent eller spela något ljud. Returnerar (allt väl, raderna)."""
    kabel, nat, godkant = win.hitta_kabel(), natverk.aktuella_nat(), mottagare.valj_nat()
    koder = win.wispr_kortkommando()
    ok_kommando = win.tillatet(koder)
    parkopplad = identitet.KLOCKA.exists()
    hk = mottagare.hk()
    mikrofoner = [m for m in mikrofon.Ljudsystem().mikrofoner() if not m.virtuell]
    rader = [
        (win.wispr_igang(), "Wispr Flow är igång", "Wispr Flow är inte igång"),
        (ok_kommando, "Wisprs kortkommando: " + (win.kortkommando_text(koder) if ok_kommando else ""),
         "Wisprs kortkommando måste vara modifierare, eventuellt plus mellanslag eller F-tangent"),
        (kabel is not None, "Ljudkabel: %s" % (kabel and kabel[1]), "Ingen virtuell ljudkabel. Installera VB-CABLE"),
        (bool(mikrofoner), "Mikrofoner: %s" % ", ".join(m.namn + (" (avstängd)" if m.avstangd else "")
                                                       for m in mikrofoner), "Datorn har ingen mikrofon"),
        (hk.igang(), "HK-47 svarar på port %d" % hk.port, "HK-47 svarar inte på port %d" % hk.port),
        (parkopplad, "Klockan är parkopplad", "Ingen klocka är parkopplad"),
        (godkant is not None, "Nätet är godkänt: %s" % (godkant and godkant.subnat),
         "Nätet är inte godkänt" if nat else "Ingen router hittades på något nät"),
        (autostart.pa(), "Startar med Windows", "Startar inte med Windows"),
    ]
    ut = [("  OK   " if ok else "  FEL  ") + (ja if ok else nej) for ok, ja, nej in rader]
    egna, fel = knappar.kontrollera()
    ut.append("  Egna knappar: %s" % (", ".join(k.namn for k in egna) or "inga. Kör: python klockmick.py knappar"))
    ut.extend("  FEL  %s" % rad for rad in fel)
    if parkopplad:
        ut.append("  Klockans fingeravtryck: " + identitet.fingeravtryck(identitet.klocka_der()))
    return all(r[0] for r in rader), ut


def _autostart(arg):
    mottagare.valj_autostart(arg != "av")
    print("Klockmick startar med Windows." if autostart.pa() else "Klockmick startar inte längre med Windows.")


def main(argv):
    val, resten = argv[0].lower() if argv else "starta", argv[1:]
    kommandon = {
        "starta": mottagare.i_fonstret,
        "bakgrund": lambda: mottagare.i_bakgrunden(kontroll),
        "installera": installera.kor,
        "nät": installera.fraga_om_nat, "nat": installera.fraga_om_nat,
        "autostart": lambda: _autostart(resten[0].lower() if resten else "på"),
    }
    if val == "knappar" and not resten:
        return knappar.kor()
    if val == "ljud" and len(resten) <= 1:
        return klipp.kor(resten[0] if resten else None)
    if resten and (val != "autostart" or len(resten) > 1 or resten[0].lower() not in ("på", "pa", "av")):
        print(__doc__)
        return 2
    if val in kommandon:
        kommandon[val]()
    elif val == "kontroll":
        ok, rader = kontroll()
        print("\n".join(rader))
        return 0 if ok else 1
    elif val in ("glöm", "glom"):
        identitet.glom()
        print("Parkopplingen och nycklarna är borttagna. Avinstallera också Klockmick på klockan.")
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
