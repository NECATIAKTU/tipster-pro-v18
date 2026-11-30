# DUNYA VERI MERKEZI V1
# Bagimsiz veri merkezi yonetim motoru

import json
import argparse
import os
from pathlib import Path
from datetime import datetime, timezone

from kaynaklar import tum_kaynaklari_kontrol
from dogrulama import kayitlari_dogrula


BASE = Path(__file__).resolve().parent
LIG_HARITASI = BASE / "lig_haritasi.json"
RAPOR = BASE / "rapor.json"


def json_oku(dosya):
    with dosya.open("r", encoding="utf-8") as f:
        return json.load(f)


def json_kaydet(dosya, veri):
    gecici = dosya.with_suffix(".json.tmp")

    with gecici.open("w", encoding="utf-8") as f:
        json.dump(
            veri,
            f,
            ensure_ascii=False,
            indent=2
        )

    os.replace(gecici, dosya)


def ligleri_kontrol():
    harita = json_oku(LIG_HARITASI)

    if harita.get("ana_sistem_baglantisi") is not False:
        raise RuntimeError("Ana sistem baglantisi yasak")

    if harita.get("otomatik_aktivasyon") is not False:
        raise RuntimeError("Otomatik aktivasyon yasak")

    ligler = harita["ligler"]
    kodlar = set()

    for lig in ligler:
        for alan in ("kod", "ulke", "lig"):
            if not lig.get(alan):
                raise ValueError("Eksik lig bilgisi")

        kod = lig["kod"]

        if kod in kodlar:
            raise ValueError("Cift lig kodu: " + kod)

        kodlar.add(kod)

    return {
        "toplam_lig": len(ligler),
        "toplam_ulke": len({
            lig["ulke"] for lig in ligler
        }),
        "aday_ligler": ligler,
        "aktif_lig": 0,
        "durum": "KAYNAK_ESLESTIRME_BEKLIYOR"
    }


def veri_merkezi_calistir():
    print("DUNYA VERI MERKEZI V1")
    print("Bagimsiz test modu")
    print("Ana sisteme baglanti yok")

    lig_raporu = ligleri_kontrol()
    kaynak_raporu = tum_kaynaklari_kontrol()

    kaynaklar = kaynak_raporu["kaynaklar"]

    erisilebilir = sum(
        k["durum"] == "ERISIM_VAR"
        for k in kaynaklar
    )

    rapor = {
        "surum": "DVM-1.0",
        "tarih_utc": datetime.now(
            timezone.utc
        ).isoformat(),
        "calisma_modu": "BAGIMSIZ_TEST",
        "ana_sistem_baglantisi": False,
        "otomatik_aktivasyon": False,
        "tahmin_uretimi": False,
        "kaynak_sayisi": len(kaynaklar),
        "erisilebilir_kaynak": erisilebilir,
        "kaynaklar": kaynaklar,
        "lig_raporu": lig_raporu,
        "mac_verisi": {
            "durum": "HENUZ_TOPLANMADI",
            "fikstur_sayisi": 0,
            "gecmis_mac_sayisi": 0
        }
    }

    json_kaydet(RAPOR, rapor)

    print(json.dumps(
        rapor,
        ensure_ascii=False,
        indent=2
    ))

    return rapor


def mac_verisini_kontrol(dosya):
    veri = json_oku(dosya)

    maclar = (
        veri.get("maclar")
        if isinstance(veri, dict)
        else veri
    )

    if not isinstance(maclar, list):
        raise ValueError("Mac listesi bulunamadi")

    sonuc = kayitlari_dogrula(maclar)

    print(json.dumps(
        sonuc,
        ensure_ascii=False,
        indent=2
    ))

    return sonuc


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--mac-dosyasi",
        type=Path,
        default=None
    )

    args = parser.parse_args()

    if args.mac_dosyasi is not None:
        mac_verisini_kontrol(args.mac_dosyasi)
    else:
        veri_merkezi_calistir()


if __name__ == "__main__":
    main()
