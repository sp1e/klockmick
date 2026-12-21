"""Klockappen som datorn kan erbjuda. Klockan hämtar den över den krypterade anslutningen och Android kontrollerar
att den är signerad med samma nyckel som den installerade appen."""
import hashlib
import json
from pathlib import Path

ROT = Path(__file__).resolve().parent.parent
APK, BESKRIVNING = ROT / "Klockmick.apk", ROT / "Klockmick.json"
MAX_STORLEK = 5 * 1024 * 1024


def version():
    """Versionsnumret på appen i mappen, eller 0 när det inte går att lita på."""
    paket = las()
    return paket[0] if paket else 0


def las():
    """(version, apk, kontrollsumma), eller None när appen saknas eller inte stämmer med sin beskrivning."""
    try:
        b = json.loads(BESKRIVNING.read_text("utf-8"))
        data = APK.read_bytes()
        summa = hashlib.sha256(data).digest()
        if summa.hex() != b["sha256"] or not 0 < len(data) <= MAX_STORLEK:
            return None
        return int(b["version"]), data, summa
    except (OSError, ValueError, KeyError, TypeError):
        return None
