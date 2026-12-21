"""Bygger Klockmick.apk med Android SDK:s egna verktyg, utan Gradle och utan nedladdningar.

Kräver JDK 17 eller senare (JAVA_HOME) och Android SDK med platforms/android-36 och build-tools 36 (ANDROID_HOME).
"""
import hashlib
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROT / "pc"))
import win  # noqa: E402

KLOCKA, BYGG, APK = ROT / "klocka", ROT / "klocka" / "bygg", ROT / "Klockmick.apk"
SIGNERING = Path.home() / ".klockmick" / "signering"


def kor(*arg, **miljo):
    r = subprocess.run([str(a) for a in arg], env={**os.environ, **miljo}, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    if r.returncode:
        sys.exit("%s misslyckades:\n%s%s" % (Path(str(arg[0])).name, r.stdout, r.stderr))


def verktyg():
    sdk, jdk = Path(os.environ.get("ANDROID_HOME", "")), Path(os.environ.get("JAVA_HOME", ""))
    jar = sdk / "platforms" / "android-36" / "android.jar"
    bt = sorted((sdk / "build-tools").glob("36*"))
    if not jar.is_file() or not bt or not (jdk / "bin" / "javac.exe").is_file():
        sys.exit(__doc__)
    return jar, bt[-1], jdk / "bin"


def signeringsnyckel(jdk):
    """Egen nyckel med slumpat lösenord, låst till Windows-kontot. Behövs för att kunna uppdatera appen."""
    lager, losen = SIGNERING / "klockmick.p12", SIGNERING / "losen.bin"
    if not lager.is_file():
        SIGNERING.mkdir(parents=True, exist_ok=True)
        nytt = secrets.token_hex(32)
        losen.write_bytes(win.skydda(nytt.encode()))
        kor(jdk / "keytool.exe", "-genkeypair", "-keystore", lager, "-storetype", "PKCS12", "-alias", "klockmick",
            "-keyalg", "EC", "-groupname", "secp256r1", "-validity", "10000", "-dname", "CN=Klockmick",
            "-storepass:env", "KM_LOSEN", KM_LOSEN=nytt)
    return lager, win.las_upp(losen.read_bytes()).decode()


def beskriv():
    """Versionen och kontrollsumman som datorn visar för klockan, se uppdatering.py."""
    version = re.search(r'versionCode="(\d+)"', (KLOCKA / "AndroidManifest.xml").read_text("utf-8"))[1]
    summa = hashlib.sha256(APK.read_bytes()).hexdigest()
    APK.with_suffix(".json").write_text(json.dumps({"version": int(version), "sha256": summa}) + "\n", encoding="utf-8")


def main():
    jar, bt, jdk = verktyg()
    if BYGG.exists():
        shutil.rmtree(BYGG)
    for m in ("klasser", "dex"):
        (BYGG / m).mkdir(parents=True)
    kor(bt / "aapt2.exe", "compile", "--dir", KLOCKA / "res", "-o", BYGG / "res.zip")
    kor(bt / "aapt2.exe", "link", "-o", BYGG / "ra.apk", "-I", jar, "--manifest", KLOCKA / "AndroidManifest.xml",
        BYGG / "res.zip")
    kor(jdk / "javac.exe", "-source", "17", "-target", "17", "-Xlint:all,-options", "-Werror", "-encoding", "UTF-8",
        "-classpath", jar, "-d", BYGG / "klasser", *sorted((KLOCKA / "src").rglob("*.java")))
    kor(jdk / "java.exe", "-cp", bt / "lib" / "d8.jar", "com.android.tools.r8.D8", "--release", "--min-api", "33",
        "--lib", jar, "--output", BYGG / "dex", *sorted((BYGG / "klasser").rglob("*.class")))
    with zipfile.ZipFile(BYGG / "ra.apk", "a", zipfile.ZIP_DEFLATED) as z:
        z.write(BYGG / "dex" / "classes.dex", "classes.dex")
    kor(bt / "zipalign.exe", "-f", "4", BYGG / "ra.apk", BYGG / "jamn.apk")
    lager, losen = signeringsnyckel(jdk)
    signerare = (jdk / "java.exe", "-jar", bt / "lib" / "apksigner.jar")
    kor(*signerare, "sign", "--ks", lager, "--ks-pass", "env:KM_LOSEN", "--v1-signing-enabled", "false",
        "--v4-signing-enabled", "false", "--out", APK, BYGG / "jamn.apk", KM_LOSEN=losen)
    kor(*signerare, "verify", "--min-sdk-version", "33", APK)
    beskriv()
    shutil.rmtree(BYGG)
    print("Klart: %s (%d kB)" % (APK, APK.stat().st_size // 1024))


if __name__ == "__main__":
    main()
