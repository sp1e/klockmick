"""Guidad installation: appen till klockan, nyckelutbyte över adb och godkännande av nätet."""
import base64
import datetime
import ipaddress
import os
import re
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

import identitet
import natverk

APK = Path(__file__).resolve().parent.parent / "Klockmick.apk"
PAKET = "se.klockmick.app"
FORSOK = 3
SOKTID = 20   # sekunder som datorn letar efter klockan innan den säger vad som är fel


class InstallationsFel(Exception):
    """Ett steg gick inte att slutföra; texten säger vad användaren ska göra."""


def _logga(rad):
    """Sparar vad som hände, så att ett fel går att läsa när fönstret är stängt. Aldrig koder eller nycklar."""
    identitet.MAPP.mkdir(parents=True, exist_ok=True)
    with open(identitet.MAPP / "installation.log", "a", encoding="utf-8") as f:
        f.write("%s %s\n" % (datetime.datetime.now().isoformat(" ", "seconds"), rad))


def kontrollera_paket():
    """Nyckelutbytet kräver cryptography. Saknas en del av det ska det visa sig innan klockan rörs."""
    try:
        from cryptography import x509  # noqa: F401
    except ImportError as e:
        raise InstallationsFel("Python-paketet cryptography går inte att använda (%s).\n"
                               "Installera det med: python -m pip install --user cryptography cffi" % e) from None


def hitta_adb():
    kandidater = [shutil.which("adb")]
    for rot in (os.environ.get("ANDROID_HOME"), Path.home() / "AppData/Local/Android/Sdk"):
        if rot:
            kandidater.append(str(Path(rot) / "platform-tools" / "adb.exe"))
    for k in kandidater:
        if k and Path(k).is_file():
            return k
    raise InstallationsFel("adb saknas. Installera det med: winget install Google.PlatformTools")


def _adb(adb, *arg, indata=None, tid=60):
    try:
        r = subprocess.run([adb, *arg], input=indata, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=tid)
    except subprocess.TimeoutExpired:
        raise InstallationsFel("Klockan svarade inte i tid (adb %s). Är dess wifi på?" % arg[0]) from None
    return r.returncode, (r.stdout + r.stderr).strip()


def _dela(adress):
    """Delar ip:port. ValueError om något av dem inte är giltigt."""
    ip, _, port = adress.partition(":")
    if not re.fullmatch(r"\d{1,5}", port, re.ASCII) or not 0 < int(port) < 65536:
        raise ValueError("ogiltig port")
    return str(ipaddress.IPv4Address(ip)), int(port)


def _ar_adress(svar):
    try:
        _dela(svar)
    except ValueError:
        return False
    return True


def _ar_kod(svar):
    return re.fullmatch(r"\d{6}", svar, re.ASCII) is not None


def _fraga(text, giltig, tips="Skriv exakt det som står på klockan."):
    while True:
        svar = input(text).strip()
        if giltig(svar):
            return svar
        print("   Det ser inte rätt ut. " + tips)


def _ja(text):
    return _fraga(text, lambda s: s.lower() in ("j", "ja", "n", "nej"), "Skriv j eller n.").lower().startswith("j")


def _fraga_adress(text):
    return _fraga(text, _ar_adress, "Skriv fyra tal med punkt emellan, sedan kolon och porten.")


def _sok(serie):
    """Letar efter klockan på nätet: "ok", "port" (klockan svarar men porten är stängd) eller "tyst"."""
    slut = time.monotonic() + SOKTID
    while time.monotonic() < slut:
        try:
            socket.create_connection(_dela(serie), timeout=3).close()
            return "ok"
        except ConnectionRefusedError:
            return "port"
        except OSError:   # inget svar än; klockans wifi kan vara på väg upp
            time.sleep(0.5)
    return "port" if natverk.svarar(_dela(serie)[0]) else "tyst"


def _hjalp_tyst(serie, nat):
    namn = natverk.wifinamn()
    print("\n   Datorn når inte klockan på %s. Det beror på nätet, inte på något du har skrivit." % serie)
    if ipaddress.ip_address(_dela(serie)[0]) not in nat.subnat:
        print("   Klockan ligger på ett annat nät än datorn (%s)." % nat.subnat)
    print("   1. Klockan: Inställningar > Anslutningar > Wi-Fi. Läs namnet på nätet den är ansluten till.")
    print("   2. Datorn är ansluten till: %s" % (namn or "(klicka på wifi-ikonen i aktivitetsfältet och läs namnet)"))
    print("      Namnen ska vara exakt lika, även slutet (5 och 2.4 är två olika nät). Byt annars nät på datorn.")
    print("   3. Är de redan lika: Inställningar > Utvecklaralternativ på klockan. Slå på valet som stänger av")
    print("      automatiskt Wi-Fi (på engelska: Turn off automatic Wi-Fi). Stäng även av Bluetooth så länge.")
    print("   4. Slå Trådlös felsökning av och på, öppna den igen och håll skärmen tänd.")


def _hitta_klockan(nat):
    """Frågar efter adressen tills datorn får kontakt. Först därefter är det någon idé att skriva en kod."""
    for _ in range(FORSOK + 2):
        serie = _fraga_adress("   Den adressen (t.ex. 192.168.1.50:41234): ")
        print("   Söker klockan i högst %d sekunder. Håll dess skärm tänd ..." % (SOKTID + 5))
        lage = _sok(serie)
        _logga("söker %s: %s" % (serie, lage))
        if lage == "ok":
            print("   Kontakt med klockan.")
            return serie
        if lage == "port":
            print("\n   Klockan svarar, men inte på den porten. Porten ändras när Trådlös felsökning slås av och på.")
        else:
            _hjalp_tyst(serie, nat)
        print("\n   Skriv adressen som står på klockan nu, under \"IP-adress och port\".")
    raise InstallationsFel("Datorn fick ingen kontakt med klockan.")


def _ansluten(adb, serie):
    """Försöker ansluta och svarar med (gick det, vad adb sade)."""
    try:
        rc, ut = _adb(adb, "connect", serie, tid=30)
    except InstallationsFel as e:
        return False, str(e)
    return rc == 0 and "connected to" in ut, ut


def _para(adb):
    """Parkopplar adb med klockan. Koden gäller bara medan den syns på klockan, så varje försök börjar om."""
    for _ in range(FORSOK):
        print("\n   Klockan: tryck på Parkoppla ny enhet. Låt sidan vara öppen tills det står Parkopplad här.")
        par = _fraga_adress("   Adressen på den sidan (t.ex. 192.168.1.50:37123): ")
        kod = _fraga("   Koden på den sidan (sex siffror): ", _ar_kod)
        rc, ut = _adb(adb, "pair", par, kod)
        _logga("adb pair: rc=%d %s" % (rc, ut))
        if rc == 0 and "Successfully paired" in ut:
            print("   Parkopplad.")
            return
        # adb svarar "protocol fault" när den aldrig nådde klockan; då är koden inte prövad.
        print("   Datorn nådde inte klockan på den adressen, så koden är inte prövad." if "protocol fault" in ut
              else "   Klockan godtog inte koden.")
        print("   Klockan ger en ny kod och en ny adress varje gång, så vi tar det igen.")
    raise InstallationsFel("Parkopplingen misslyckades: %s" % ut)


def anslut(adb, nat):
    """Ansluter adb till klockan, parkopplar först om det behövs, och returnerar klockans adress."""
    print("\n1. Gör så här på klockan (den ska vara på samma wifi som datorn):")
    print("   Inställningar > Om klockan > Programvaruinformation: tryck fem gånger på Programvaruversion.")
    print("   Inställningar > Utvecklaralternativ: slå på ADB-felsökning och Trådlös felsökning.")
    print("   Slå där även på valet som stänger av automatiskt Wi-Fi (på engelska: Turn off automatic Wi-Fi).")
    print("   Annars släcker klockan sitt wifi, och då når datorn den inte.")
    print("   Öppna Trådlös felsökning. Där står en adress under \"IP-adress och port\".\n")
    serie = _hitta_klockan(nat)
    ok, ut = _ansluten(adb, serie)
    _logga("adb connect före parkoppling: %s" % ut)
    if not ok:
        _para(adb)
    for kvar in reversed(range(FORSOK)):
        ok, ut = (True, ut) if ok else _ansluten(adb, serie)
        _logga("adb connect: %s" % ut)
        if ok:
            print("   Ansluten till klockan.")
            return serie
        if kvar:
            print("\n   Ingen kontakt på %s. Titta på klockan, under \"IP-adress och port\"." % serie)
            serie = _fraga_adress("   Adressen som står där nu: ")
    raise InstallationsFel("Anslutningen misslyckades: %s" % ut)


def installera_app(adb, serie):
    if not APK.is_file():
        raise InstallationsFel("%s saknas. Bygg appen med: python bygg.py" % APK)
    _, typ = _adb(adb, "-s", serie, "shell", "getprop ro.build.characteristics")
    if "watch" not in typ:
        raise InstallationsFel("Enheten på %s är ingen klocka." % serie)
    rc, ut = _adb(adb, "-s", serie, "install", "-r", str(APK), tid=180)
    if rc or "Success" not in ut:
        tips = " Avinstallera den gamla Klockmick på klockan först." if "UPDATE_INCOMPATIBLE" in ut else ""
        raise InstallationsFel("Appen gick inte att installera: %s%s" % (ut, tips))


def tillat_uppdateringar(adb, serie):
    """Låter appen installera nya versioner av sig själv, så att klockan inte behöver utvecklarläget nästa gång."""
    rc, ut = _adb(adb, "-s", serie, "shell", "appops set %s REQUEST_INSTALL_PACKAGES allow" % PAKET)
    _logga("lov att uppdatera: rc=%d %s" % (rc, ut))
    if rc or ut:
        print("   Klockan sa nej till att appen uppdaterar sig själv. Den frågar dig i stället nästa gång.")


def samma_klocka():
    """Ska parkopplingen som finns behållas? Då räcker det att appen byts ut."""
    return identitet.KLOCKA.exists() and _ja("Är det samma klocka som du redan använder med Klockmick? (j/n) ")


def parkoppla(adb, serie, ip, port=identitet.PORT):
    """Byter certifikat och returnerar klockans. De privata nycklarna stannar där de skapades."""
    identitet.skapa()
    der = identitet.dator_der()
    # Skickas på stdin, så att söknyckeln inte syns i datorns processlista.
    kommando = ("am broadcast --include-stopped-packages -n %s/.Parkoppling --es cert %s --es sok %s --es ip %s "
                "--ei port %d\ninput keyevent WAKEUP\nam start -n %s/.Skarm\nexit\n"
                % (PAKET, identitet.b64(der), identitet.soknyckel().hex(), ip, port, PAKET))
    rc, ut = _adb(adb, "-s", serie, "shell", indata=kommando)
    svar = re.search(r'result=1, data="([A-Za-z0-9+/=]+)"', ut)
    if rc or not svar:
        raise InstallationsFel("Klockan godtog inte parkopplingen: %s" % ut[-300:])
    return base64.b64decode(svar[1], validate=True)


def bekrafta(klocka):
    """Godkänner klockan först när koden på dess skärm stämmer. adb kontrollerar inte själv vem som svarar."""
    ratt = identitet.parkod(klocka)
    print("\nKlockan visar nu två rader med åtta siffror.")
    print("   Rör inte klockans skärm än: ett tryck på en sekund tar bort siffrorna för gott.")
    print("   Är de borta: stäng fönstret och kör installationen igen, så får du nya.")
    for _ in range(3):
        if re.sub(r"\D", "", input("   Skriv alla 16 siffrorna: ")) == ratt:
            identitet.spara_klocka(klocka)
            return
        print("   Koden stämmer inte.")
    identitet.glom_parkoppling()
    raise InstallationsFel("Koden stämde inte, så ingen klocka är godkänd. Visade klockan ingen kod kan en annan "
                           "enhet på nätet ha svarat i dess ställe.")


def fraga_om_nat():
    """Visar nätet och godkänner det efter ett ja. Returnerar nätet eller None."""
    nat = natverk.aktuella_nat()
    if not nat:
        print("Datorn verkar inte vara ansluten till något nät med en router.")
        return None
    n = nat[0]
    print("Datorn är på nätet %s, routern har MAC-adressen %s." % (n.subnat, n.avtryck.split()[0]))
    if n.avtryck in identitet.godkanda_nat():
        print("Nätet är redan godkänt.")
        return n
    if not _ja("Är det här ditt hemnät, och ska Klockmick få lyssna på det? (j/n) "):
        print("Nätet är inte godkänt. Klockmick lyssnar inte här.")
        return None
    identitet.godkann_nat(n.avtryck)
    print("Nätet är godkänt.")
    return n


def _byt_nycklar(adb, serie, ip):
    print("3. Byter nycklar ...")
    klocka = parkoppla(adb, serie, ip)
    _logga("nycklarna är utbytta")
    bekrafta(klocka)
    _logga("klart, klockan är parkopplad")
    print("\nKlart. Klockan är parkopplad.")
    print("\nGör det här nu:")
    print("   1. Håll ett finger på koden på klockan i en sekund och tillåt mikrofonen.")


def _behall_nycklarna(adb, serie):
    _adb(adb, "-s", serie, "shell", "input keyevent WAKEUP; am start -n %s/.Skarm" % PAKET)
    _logga("klart, appen är uppdaterad och parkopplingen är kvar")
    print("\nKlart. Appen är uppdaterad och parkopplingen är kvar.")
    print("\nGör det här nu:")
    print("   1. Titta på klockan. Står det \"Inte parkopplad\": kör installationen igen och svara n på frågan om")
    print("      det är samma klocka.")


def _installera(adb, nat, serie, samma):
    print("\n2. Installerar appen ...")
    installera_app(adb, serie)
    _logga("appen är installerad")
    tillat_uppdateringar(adb, serie)
    if samma:
        _behall_nycklarna(adb, serie)
    else:
        _byt_nycklar(adb, serie, nat.ip)
    print("   2. Återställ klockan under Inställningar > Utvecklaralternativ: stäng av Trådlös felsökning,")
    print("      ADB-felsökning och valet om automatiskt Wi-Fi. Slå på Bluetooth igen om du stängde av det.")
    print("   3. Starta mottagaren om den inte är igång: dubbelklicka på \"Starta Klockmick.cmd\".")


def kor():
    serie = adb = None
    try:
        _logga("--- installationen startar")
        kontrollera_paket()
        adb = hitta_adb()
        print("Klockmick installeras på klockan.\n")
        nat = fraga_om_nat()
        if nat is None:
            raise InstallationsFel("Installationen kräver ett godkänt nät.")
        samma = samma_klocka()
        serie = anslut(adb, nat)
        _installera(adb, nat, serie, samma)
    except InstallationsFel as e:
        _logga("avbrutet: %s" % e)
        sys.exit("\nAvbrutet: %s" % e)
    except (KeyboardInterrupt, EOFError):
        _logga("avbrutet av användaren")
        sys.exit("\nAvbrutet.")
    except Exception as e:
        _logga("oväntat fel: %s: %s" % (type(e).__name__, e))
        raise
    finally:
        if serie:
            _adb(adb, "disconnect", serie)
