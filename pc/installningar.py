"""Valen i menyn. Ligger i ~/.klockmick/installningar.json."""
import json

import identitet

FIL = identitet.MAPP / "installningar.json"
STANDARD = {"hk47_port": 4748, "bada_mikrofonerna": True, "autostart_vald": False}


def las():
    try:
        sparat = json.loads(FIL.read_text("utf-8"))
        return {k: sparat[k] if type(sparat.get(k)) is type(v) else v for k, v in STANDARD.items()}
    except (OSError, ValueError, AttributeError):
        return dict(STANDARD)


def satt(**nya):
    identitet.skriv(FIL, json.dumps({**las(), **nya}, indent=1).encode())
