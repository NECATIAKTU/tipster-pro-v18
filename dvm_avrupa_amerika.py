"""
TIPSTER PRO V18
DVM AVRUPA AMERIKA V1
Bagimsiz kaynak kesif ve veri denetimi.
"""

import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.request import Request, urlopen

API = (
    "https://api.github.com/repos/"
    "openfootball/football.json/git/trees/"
    "master?recursive=1"
)

RAW = (
    "https://raw.githubusercontent.com/"
    "openfootball/football.json/master/"
)

CIKTI = Path("dvm_avrupa_amerika_raporu.json")

AVRUPA = set("""
al ad am at az by be ba bg hr cy cz
dk en ee fo fi fr ge de gi gr hu is
il it kz xk lv lt lu mt md me mk nl
ni no pl pt ie ro ru sm sc rs sk si
es se ch tr ua wa gb
""".split())

AMERIKA = set("""
ar bo br ca cl co cr ec sv gt hn
mx ni pa py pe us uy ve bz
""".split())

ULKELER = AVRUPA | AMERIKA

def veri_al(url):
    req = Request(
        url,
        headers={
            "User-Agent": "TIPSTER-PRO-V18",
            "Accept": "application/json"
        }
    )

    with urlopen(req, timeout=30) as cevap:
        return json.load(cevap)


def kaynaklari_bul(simdi):
    agac = veri_al(API)

    if agac.get("truncated"):
        raise RuntimeError("Eksik kaynak katalogu")

    y = simdi.year

    sezonlar = {
        str(y),
        str(y - 1),
        f"{y}-{str(y + 1)[-2:]}",
        f"{y - 1}-{str(y)[-2:]}",
        f"{y - 2}-{str(y - 1)[-2:]}"
    }

    yollar = []

    for kayit in agac.get("tree", []):
        yol = kayit.get("path", "")

        if kayit.get("type") != "blob":
            continue

        parcalar = yol.split("/")

        if len(parcalar) != 2:
            continue

        sezon, dosya = parcalar

        if sezon not in sezonlar:
            continue

        if not re.fullmatch(
            r"[a-z]{2}\.[a-z0-9.]+\.json",
            dosya
        ):
            continue

        ulke = dosya.split(".")[0]

        if ulke not in ULKELER:
            continue

        yollar.append(yol)

    return sorted(set(yollar))


def skor_gecerli(skor):
    return (
        isinstance(skor, list)
        and len(skor) == 2
        and all(
            type(x) is int and x >= 0
            for x in skor
        )
    )


def maclari_incele(veri, yol, simdi):
    takimlar = set()
    gecmis150 = {}
    gecmis365 = {}
    fikstur_adaylari = {}
    tarih_var_saat_yok = 0
    reddedilen = 0
    celiskiler = set()

    maclar = veri.get("matches")

    if not isinstance(maclar, list):
        raise ValueError("Matches listesi bulunamadi")

    for mac in maclar:
        try:
            gun = datetime.strptime(
                mac["date"], "%Y-%m-%d"
            ).date()

            ev = mac["team1"].strip()
            dep = mac["team2"].strip()

            if not ev or not dep:
                raise ValueError("Takim eksik")

            if ev.casefold() == dep.casefold():
                raise ValueError("Ayni takim")

            takimlar.update((ev, dep))

            kimlik = (
                gun.isoformat(),
                ev.casefold(),
                dep.casefold()
            )

            skor = (mac.get("score") or {}).get("ft")

            temel = {
                "tarih": gun.isoformat(),
                "ev_sahibi": ev,
                "deplasman": dep,
                "kaynak": "OpenFootball",
                "kaynak_dosya": yol
            }

            if gun < simdi.date():

                if not skor_gecerli(skor):
                    reddedilen += 1
                    continue

                temel.update({
                    "ev_gol": skor[0],
                    "dep_gol": skor[1],
                    "durum": "FINISHED"
                })

                fark = (simdi.date() - gun).days

                if fark <= 365:
                    eski = gecmis365.get(kimlik)

                    if eski and eski != temel:
                        celiskiler.add(kimlik)

                    gecmis365[kimlik] = temel

                if fark <= 150:
                    gecmis150[kimlik] = temel

            elif skor is None:

                saat = mac.get("time")

                if not isinstance(saat, str):
                    tarih_var_saat_yok += 1
                    continue

                datetime.strptime(saat, "%H:%M")

                temel.update({
                    "yerel_saat": saat,
                    "durum": "ADAY",
                    "saat_dilimi_dogrulandi": False
                })

                fikstur_adaylari[kimlik] = temel

        except (
            KeyError, ValueError, TypeError,
            AttributeError
        ):
            reddedilen += 1

    for kimlik in celiskiler:
        gecmis150.pop(kimlik, None)
        gecmis365.pop(kimlik, None)

    return {
        "kaynak_dosya": yol,
        "lig": veri.get("name", yol),
        "takim_sayisi": len(takimlar),
        "takimlar": sorted(takimlar),
        "gecmis150_sayisi": len(gecmis150),
        "gecmis365_sayisi": len(gecmis365),
        "fikstur_aday_sayisi": len(fikstur_adaylari),
        "saat_eksik": tarih_var_saat_yok,
        "reddedilen": reddedilen,
        "celiski": len(celiskiler),
        "gecmis150": list(gecmis150.values()),
        "gecmis365": list(gecmis365.values()),
        "fikstur_adaylari": list(
            fikstur_adaylari.values()
        ),
        "otomatik_aktivasyon": False
    }


def main():
    simdi = datetime.now(timezone.utc)

    yollar = kaynaklari_bul(simdi)

    raporlar = []
    hatalar = []

    print("BULUNAN KAYNAK DOSYASI:", len(yollar))

    for yol in yollar:
        try:
            veri = veri_al(RAW + yol)

            rapor = maclari_incele(
                veri, yol, simdi
            )

            raporlar.append(rapor)

            print(
                yol,
                "TAKIM:", rapor["takim_sayisi"],
                "150:", rapor["gecmis150_sayisi"],
                "365:", rapor["gecmis365_sayisi"],
                "FIKSTUR:",
                rapor["fikstur_aday_sayisi"]
            )

        except Exception as hata:
            hatalar.append({
                "dosya": yol,
                "hata": str(hata)
            })

            print("KAYNAK HATASI:", yol, hata)

    sonuc = {
        "sistem": "DVM AVRUPA AMERIKA V1",
        "olusturulma": simdi.isoformat(),
        "bulunan_dosya": len(yollar),
        "okunan_dosya": len(raporlar),
        "hata_sayisi": len(hatalar),
        "otomatik_aktivasyon": False,
        "ligler": raporlar,
        "hatalar": hatalar
    }

    gecici = CIKTI.with_suffix(".tmp")

    gecici.write_text(
        json.dumps(
            sonuc,
            ensure_ascii=False,
            indent=2
        ),
        encoding="utf-8"
    )

    gecici.replace(CIKTI)

    print("OKUNAN DOSYA:", len(raporlar))
    print("HATALI DOSYA:", len(hatalar))
    print("RAPOR:", CIKTI)


if __name__ == "__main__":
    main()
