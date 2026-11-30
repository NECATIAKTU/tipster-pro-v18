# DUNYA VERI MERKEZI V1
# Gercek mac verisi toplama modulu

import json
from datetime import datetime, timezone
from urllib.request import Request, urlopen
from urllib.parse import quote
from zoneinfo import ZoneInfo

from dogrulama import kayitlari_dogrula

TIMEOUT = 25

OPENLIGA = "https://api.openligadb.de"

OPENFOOTBALL = (
    "https://raw.githubusercontent.com/"
    "openfootball/football.json/master"
)


def json_getir(url):
    istek = Request(
        url,
        headers={
            "User-Agent": "TipsterProV18/1.0",
            "Accept": "application/json"
        }
    )

    with urlopen(istek, timeout=TIMEOUT) as cevap:
        return json.load(cevap)


def openligadb_ligleri():
    veri = json_getir(
        OPENLIGA + "/getavailableleagues"
    )

    if not isinstance(veri, list):
        raise ValueError("Gecersiz lig listesi")

    return veri


def openligadb_maclari(kod, sezon, lig_kodu):
    url = (
        OPENLIGA + "/getmatchdata/"
        + quote(str(kod), safe="")
        + "/" + str(int(sezon))
    )

    veri = json_getir(url)

    if not isinstance(veri, list):
        raise ValueError("Gecersiz mac listesi")

    maclar = []

    for m in veri:
        try:
            tarih = m["matchDateTimeUTC"]

            dt = datetime.fromisoformat(
                tarih.replace("Z", "+00:00")
            )

            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)

            dt = dt.astimezone(timezone.utc)

            bitmis = m.get("matchIsFinished")
            skorlar = m.get("matchResults") or []

            ev_gol = None
            dep_gol = None

            if bitmis is True:
                skor = next(
                    (
                        s for s in skorlar
                        if s.get("resultTypeID") == 2
                    ),
                    None
                )

                if skor is None:
                    continue

                ev_gol = skor["pointsTeam1"]
                dep_gol = skor["pointsTeam2"]
                durum = "FINISHED"

            elif bitmis is False:
                if skorlar:
                    continue

                durum = "SCHEDULED"

            else:
                continue

            maclar.append({
                "kaynak_id": str(m["matchID"]),
                "lig_kodu": lig_kodu,
                "ev_sahibi": m["team1"]["teamName"],
                "deplasman": m["team2"]["teamName"],
                "tarih": dt.isoformat(),
                "ev_gol": ev_gol,
                "dep_gol": dep_gol,
                "durum": durum,
                "kaynak": "OpenLigaDB"
            })

        except (
            KeyError, TypeError, ValueError,
            AttributeError
        ):
            continue

    return kayitlari_dogrula(maclar)


def openfootball_maclari(
    sezon, dosya, lig_kodu, saat_dilimi
):
    url = (
        OPENFOOTBALL + "/"
        + quote(sezon, safe="")
        + "/" + quote(dosya, safe="")
    )

    veri = json_getir(url)

    if not isinstance(veri.get("matches"), list):
        raise ValueError("Mac listesi bulunamadi")

    maclar = []

    for m in veri["matches"]:
        try:
            saat = m.get("time")

            # Saati bilinmeyen maclari uydurma.
            if not saat:
                continue

            dt = datetime.fromisoformat(
                m["date"] + "T" + saat
            )

            dt = dt.replace(
                tzinfo=ZoneInfo(saat_dilimi)
            ).astimezone(timezone.utc)

            skor = m.get("score") or {}
            ft = skor.get("ft")

            ev_gol = None
            dep_gol = None

            if (
                isinstance(ft, list)
                and len(ft) == 2
            ):
                ev_gol, dep_gol = ft
                durum = "FINISHED"

            elif ft is None:
                durum = "SCHEDULED"

            else:
                continue

            maclar.append({
                "lig_kodu": lig_kodu,
                "ev_sahibi": m["team1"],
                "deplasman": m["team2"],
                "tarih": dt.isoformat(),
                "ev_gol": ev_gol,
                "dep_gol": dep_gol,
                "durum": durum,
                "kaynak": "OpenFootball"
            })

        except (
            KeyError, TypeError, ValueError,
            AttributeError
        ):
            continue

    return kayitlari_dogrula(maclar)


def kaynak_testi():
    rapor = {
        "surum": "DVM-1.0",
        "ana_sistem_baglantisi": False,
        "kaynaklar": []
    }

    testler = [
        (
            "OpenLigaDB",
            lambda: openligadb_maclari(
                "bl1", 2026, "ger.1"
            )
        ),
        (
            "OpenFootball",
            lambda: openfootball_maclari(
                "2026-27",
                "en.1.json",
                "eng.1",
                "Europe/London"
            )
        )
    ]

    for ad, fonksiyon in testler:
        try:
            sonuc = fonksiyon()
            maclar = sonuc["maclar"]

            rapor["kaynaklar"].append({
                "kaynak": ad,
                "durum": (
                    "VERI_VAR"
                    if maclar else "VERI_YOK"
                ),
                "gecmis": sum(
                    m["durum"] == "FINISHED"
                    for m in maclar
                ),
                "fikstur": sum(
                    m["durum"] == "SCHEDULED"
                    for m in maclar
                ),
                "dogrulama": sonuc
            })

        except Exception as hata:
            rapor["kaynaklar"].append({
                "kaynak": ad,
                "durum": "KAYNAK_HATASI",
                "hata": str(hata)
            })

    return rapor


if __name__ == "__main__":
    print(json.dumps(
        kaynak_testi(),
        ensure_ascii=False,
        indent=2
    ))
