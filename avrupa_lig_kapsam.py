"""UEFA top-flight coverage registry; no network and no changes to prediction logic."""
import json
from pathlib import Path

def kayitlari_al():
    path = Path(__file__).with_name("avrupa_ust_ligler.json")
    return json.loads(path.read_text(encoding="utf-8"))["ligler"]

def eksik_fikstur_ligleri():
    return [r for r in kayitlari_al() if r["durum"] == "candidate_unverified"]

def motor_eksikleri():
    """TIPSTER PRO Avrupa lig kapsam kontrolu."""

import json
from pathlib import Path


def kayitlari_al():
    path = Path(__file__).with_name(
        "avrupa_ust_ligler.json"
    )
    return json.loads(
        path.read_text(encoding="utf-8")
    )["ligler"]


def eksik_fikstur_ligleri():
    return [
        r for r in kayitlari_al()
        if r.get("durum") in (
            "candidate_unverified",
            "pending_verification"
        )
        and r.get("espn_adayi")
        and r.get("ust_lig")
    ]


def motor_eksikleri():
    return [
        r for r in kayitlari_al()
        if r.get("ust_lig")
        and not r.get("tahmin_motoruna_bagli")
    ]


def kaynak_bekleyen_ligler():
    return [
        r for r in kayitlari_al()
        if r.get("ust_lig")
        and not r.get("espn_adayi")
    ]
