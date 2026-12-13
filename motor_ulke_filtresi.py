import json
from pathlib import Path

DOSYA = Path(__file__).resolve().parent / "motor_ulke_dagilimi.json"

with DOSYA.open("r", encoding="utf-8") as f:
    DAGILIM = json.load(f)

def ulke_kodu(lig):
    return str(lig or "").strip().lower().split(".")[0]

def izin_var(motor, lig):
    if motor not in DAGILIM:
        return True

    return ulke_kodu(lig) in DAGILIM[motor]

def motor_maclari(motor, maclar):
    return [
        mac for mac in maclar
        if izin_var(
            motor,
            mac.get("lig_kodu") or mac.get("lig")
        )
    ]
