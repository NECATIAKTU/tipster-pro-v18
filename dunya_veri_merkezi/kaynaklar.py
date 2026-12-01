# DUNYA VERI MERKEZI V1
# Bagimsiz kaynak kontrol modulu

import json
import os
from datetime import datetime, timezone
from urllib.request import Request, urlopen

TIMEOUT = 25

KAYNAKLAR = {
    "openfootball": {
        "ad": "OpenFootball",
        "url": "https://raw.githubusercontent.com/openfootball/football.json/master/2026-27/en.1.json",
        "format": "json_matches",
        "ucretli": False,
        "api_key": False,
    },
    "openligadb": {
        "ad": "OpenLigaDB",
        "url": "https://api.openligadb.de/getavailableleagues",
        "format": "json",
        "ucretli": False,
        "api_key": False,
    },
    "football_data": {
        "ad": "Football-Data.co.uk",
        "url": "https://www.football-data.co.uk/new/Latest_Results.csv",
        "format": "csv",
        "ucretli": False,
        "api_key": False,
    },
}


def kaynak_kontrol(kod, kaynak):
    sonuc = {
        "kod": kod,
        "kaynak": kaynak["ad"],
        "durum": "DOGRULANMADI",
        "veri_sayisi": 0,
        "hata": None,
    }
    if kod == "football_data":
        if os.getenv("DVM_FOOTBALL_DATA_IZIN") != "1":
            sonuc["durum"] = "INDIRME_IZNI_BEKLIYOR"
            return sonuc
    try:
        istek = Request(
            kaynak["url"],
            headers={
                "User-Agent": "TipsterProV18-DataCenter/1.0"
            },
        )

        with urlopen(istek, timeout=TIMEOUT) as cevap:
            veri = cevap.read()

        if kaynak["format"] in ("json", "json_matches"):
            kayitlar = json.loads(veri)

            if kaynak["format"] == "json_matches":
                if not isinstance(kayitlar, dict):
                    raise ValueError("Gecersiz JSON")
                kayitlar = kayitlar.get("matches")

            if not isinstance(kayitlar, list):
                raise ValueError("Beklenen liste bulunamadi")

            sonuc["veri_sayisi"] = len(kayitlar)

        elif kaynak["format"] == "csv":
            import csv
            import io

            metin = veri.decode("utf-8-sig")
            okuyucu = csv.DictReader(io.StringIO(metin))

            if not okuyucu.fieldnames:
                raise ValueError("CSV basligi bulunamadi")

            if not {"Home", "Away"}.issubset(
                okuyucu.fieldnames
            ):
                raise ValueError("Takim sutunlari eksik")

            sonuc["veri_sayisi"] = sum(
                1 for satir in okuyucu
                if satir.get("Home") and satir.get("Away")
            )

        if sonuc["veri_sayisi"] > 0:
            sonuc["durum"] = "ERISIM_VAR"
        else:
            sonuc["durum"] = "VERI_YOK"

    except Exception as hata:
        sonuc["durum"] = "KAYNAK_HATASI"
        sonuc["hata"] = str(hata)

    return sonuc


def tum_kaynaklari_kontrol():
    return {
        "surum": "DUNYA VERI MERKEZI V1",
        "tarih_utc": datetime.now(timezone.utc).isoformat(),
        "ana_sistem_baglantisi": False,
        "kaynaklar": [
            kaynak_kontrol(kod, kaynak)
            for kod, kaynak in KAYNAKLAR.items()
        ],
    }


if __name__ == "__main__":
    rapor = tum_kaynaklari_kontrol()
    print(json.dumps(
        rapor,
        ensure_ascii=False,
        indent=2
    ))
