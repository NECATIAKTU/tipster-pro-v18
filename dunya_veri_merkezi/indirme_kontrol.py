# DUNYA VERI MERKEZI V1.7
# Haftalik indirme kontrolu

import json
import os
from pathlib import Path
from datetime import datetime, timezone, timedelta

BASE = Path(__file__).resolve().parent
KAYIT = BASE / "indirme_gecmisi.json"

BEKLEME_GUNU = 7


def gecmis_oku():
    if not KAYIT.exists():
        raise FileNotFoundError("Indirme gecmisi bulunamadi")
    

    with KAYIT.open("r", encoding="utf-8") as f:
        veri = json.load(f)

    if not isinstance(veri, dict):
        raise ValueError("Gecersiz indirme gecmisi")

    return veri


def gecmis_kaydet(veri):
    gecici = KAYIT.with_suffix(".json.tmp")

    with gecici.open("w", encoding="utf-8") as f:
        json.dump(veri, f, indent=2)
        f.flush()
        os.fsync(f.fileno())

    os.replace(gecici, KAYIT)


def indirme_uygun(kaynak):
    try:
        gecmis = gecmis_oku()
        son = gecmis.get(kaynak)

        if son is None:
            return True

        tarih = datetime.fromisoformat(son)
        simdi = datetime.now(timezone.utc)

        return simdi - tarih >= timedelta(
            days=BEKLEME_GUNU
        )

    except Exception:
        return False


def indirme_kaydet(kaynak):
    if not indirme_uygun(kaynak):
        raise PermissionError(
            "Haftalik indirme siniri"
        )

    gecmis = gecmis_oku()
    gecmis[kaynak] = datetime.now(
        timezone.utc
    ).isoformat()

    gecmis_kaydet(gecmis)
