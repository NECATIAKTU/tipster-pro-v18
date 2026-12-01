# DUNYA VERI MERKEZI V1.2
# Bagimsiz gercek mac verisi toplama motoru

import csv
import io
import json
from datetime import datetime, timezone
from urllib.request import Request, urlopen
from urllib.parse import quote, urlparse
from zoneinfo import ZoneInfo

from dogrulama import kayitlari_dogrula

TIMEOUT = 25

OPENLIGA = "https://api.openligadb.de"

OPENFOOTBALL = (
    "https://raw.githubusercontent.com/"
    "openfootball/football.json/master"
)

FOOTBALL_DATA = (
    "https://www.football-data.co.uk/new/"
)
OPENFOOTBALL_EUROPE = (
    "https://openfootball.github.io/europe/"
)

def veri_getir(url):
    alan = (urlparse(url).hostname or "").lower()
    if alan == "football-data.co.uk" or alan.endswith(".football-data.co.uk"):
        from indirme_kontrol import indirme_uygun

        if not indirme_uygun("football_data"):
            raise PermissionError("Haftalik indirme siniri")

        raise PermissionError("Football-Data indirmeleri kapali")
    istek = Request(
        url,
        headers={
            "User-Agent": "TipsterProV18/1.1"
        }
    )

    with urlopen(istek, timeout=TIMEOUT) as cevap:
        return cevap.read()


def json_getir(url):
    return json.loads(veri_getir(url))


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
            dt = datetime.fromisoformat(
                m["matchDateTimeUTC"].replace(
                    "Z", "+00:00"
                )
            )

            if dt.tzinfo is None:
                dt = dt.replace(
                    tzinfo=timezone.utc
                )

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
                "sezon": str(sezon),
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
    sezon, dosya, lig_kodu, saat_dilimi,
    avrupa=False
):
    taban = (
        OPENFOOTBALL_EUROPE
        if avrupa else OPENFOOTBALL
    )

    if avrupa:
        url = (
            taban.rstrip("/") + "/"
            + quote(dosya, safe="")
        )
    else:
        url = (
            taban.rstrip("/") + "/"
            + quote(sezon, safe="")
            + "/" + quote(dosya, safe="")
        )

    veri = json_getir(url)

    if not isinstance(veri, dict):
        raise ValueError("Gecersiz JSON")

    if not isinstance(veri.get("matches"), list):
        raise ValueError("Mac listesi bulunamadi")

    maclar = []
    eski_fikstur = 0
    saat_eksik = 0

    now = datetime.now(timezone.utc)

    for m in veri["matches"]:
        try:
            saat = m.get("time")
            ft = (m.get("score") or {}).get("ft")

            ev_gol = None
            dep_gol = None

            if isinstance(ft, list) and len(ft) == 2:
                ev_gol, dep_gol = ft
                durum = "FINISHED"

            elif ft is None:
                durum = "SCHEDULED"

            else:
                continue

            if not saat:
                saat_eksik += 1

                if durum != "FINISHED":
                    continue

                dt = datetime.strptime(
                    m["date"], "%Y-%m-%d"
                ).date()

                if dt >= now.date():
                    continue

            else:
                dt = datetime.fromisoformat(
                    m["date"] + "T" + saat
                )

                dt = dt.replace(
                    tzinfo=ZoneInfo(saat_dilimi)
                ).astimezone(timezone.utc)

                if durum == "SCHEDULED" and dt <= now:
                    eski_fikstur += 1
                    continue

            maclar.append({
                "sezon": str(sezon),
                "lig_kodu": lig_kodu,
                "ev_sahibi": m["team1"],
                "deplasman": m["team2"],
                "tarih": dt.isoformat(),
                "ev_gol": ev_gol,
                "dep_gol": dep_gol,
                "durum": durum,
                "kaynak": "OpenFootball-Europe" if avrupa else "OpenFootball"
            })

        except (
            KeyError, TypeError, ValueError,
            AttributeError
        ):
            continue

    sonuc = kayitlari_dogrula(maclar)
    sonuc["eski_fikstur"] = eski_fikstur
    sonuc["saat_eksik"] = saat_eksik

    return sonuc


def tarih_oku(metin):
    for bicim in (
        "%d/%m/%Y",
        "%d/%m/%y",
        "%Y-%m-%d"
    ):
        try:
            return datetime.strptime(
                metin, bicim
            ).date()

        except ValueError:
            continue

    raise ValueError("Tarih okunamadi")


def football_data_maclari(
    dosya, lig_kodu, saat_dilimi
):
    if dosya.startswith("mmz4281/"):
        url = "https://www.football-data.co.uk/" + dosya
    else:
        url = FOOTBALL_DATA + dosya

    ham = veri_getir(url)

    try:
        metin = ham.decode("utf-8-sig")
    except UnicodeDecodeError:
        metin = ham.decode("cp1252")

    okuyucu = csv.DictReader(
        io.StringIO(metin)
    )

    alanlar = set(okuyucu.fieldnames or [])

    eski_format = {"Date", "Home", "Away", "HG", "AG"}
    yeni_format = {"Date", "HomeTeam", "AwayTeam", "FTHG", "FTAG"}

    if eski_format.issubset(alanlar):
        ev_alan, dep_alan = "Home", "Away"
        ev_gol_alan, dep_gol_alan = "HG", "AG"
    elif yeni_format.issubset(alanlar):
        ev_alan, dep_alan = "HomeTeam", "AwayTeam"
        ev_gol_alan, dep_gol_alan = "FTHG", "FTAG"
    else:
        raise ValueError("CSV sutunlari uyumsuz")

    maclar = []
    tarihli_skorlar = []
    hatali = 0

    now = datetime.now(timezone.utc)

    for m in okuyucu:
        try:
            tarih = tarih_oku(m["Date"].strip())
            ev_gol = int(m[ev_gol_alan])
            dep_gol = int(m[dep_gol_alan])

            ev = m[ev_alan].strip()
            dep = m[dep_alan].strip()

            if not ev or not dep or ev == dep:
                raise ValueError("Gecersiz takim")

            if not (
                0 <= ev_gol <= 99
                and 0 <= dep_gol <= 99
            ):
                raise ValueError("Gecersiz skor")

            if tarih > now.date():
                raise ValueError("Gelecek tarihli skor")

            maclar.append({
                "lig_kodu": lig_kodu,
                "ev_sahibi": ev,
                "deplasman": dep,
                "tarih": tarih.isoformat(),
                "ev_gol": ev_gol,
                "dep_gol": dep_gol,
                "durum": "FINISHED",
                "kaynak": "Football-Data"
            })

        except (
            KeyError, TypeError, ValueError,
            AttributeError
        ):
            hatali += 1

    sonuc = kayitlari_dogrula(maclar)

    sonuc["saat_bekleyen"] = len(
        tarihli_skorlar
    )

    sonuc["tarihli_skorlar"] = tarihli_skorlar
    sonuc["hatali_csv"] = hatali

    return sonuc


def kaynak_testi():
    rapor = {
        "surum": "DVM-1.1",
        "ana_sistem_baglantisi": False,
        "otomatik_aktivasyon": False,
        "kaynaklar": []
    }

    testler = [
        (
            "OpenLigaDB",
            "ger.1",
            lambda: openligadb_maclari(
                "bl1", 2026, "ger.1"
            )
        ),
        (
            "OpenFootball",
            "eng.1",
            lambda: openfootball_maclari(
                "2026-27",
                "en.1.json",
                "eng.1",
                "Europe/London"
            )
        ),
        (
            "Football-Data",
            "rou.1",
            lambda: football_data_maclari(
                "ROU.csv",
                "rou.1",
                "Europe/Bucharest"
            )
        ),
        (
            "Football-Data",
            "fin.1",
            lambda: football_data_maclari(
                "FIN.csv",
                "fin.1",
                "Europe/Helsinki"
            )
        ),
        (
            "Football-Data",
            "rus.1",
            lambda: football_data_maclari(
                "RUS.csv",
                "rus.1",
                "Europe/Moscow"
            )
        )
    ]

    for ad, lig, fonksiyon in testler:
        try:
            sonuc = fonksiyon()
            maclar = sonuc["maclar"]

            gecmis = sum(
                m["durum"] == "FINISHED"
                for m in maclar
            )

            fikstur = sum(
                m["durum"] == "SCHEDULED"
                for m in maclar
            )

            saat_bekleyen = sonuc.get(
                "saat_bekleyen", 0
            )

            if gecmis and fikstur:
                durum = "GECMIS_VE_FIKSTUR_VAR"
            elif gecmis:
                durum = "SADECE_GECMIS_VAR"
            elif fikstur:
                durum = "SADECE_FIKSTUR_VAR"
            elif saat_bekleyen:
                durum = "SAAT_DOGRULAMA_BEKLIYOR"
            else:
                durum = "VERI_YOK"

            rapor["kaynaklar"].append({
                "kaynak": ad,
                "lig_kodu": lig,
                "durum": durum,
                "gecmis": gecmis,
                "fikstur": fikstur,
                "saat_bekleyen": saat_bekleyen,
                "eski_fikstur": sonuc.get(
                    "eski_fikstur", 0
                ),
                "reddedilen": sonuc["reddedilen"],
                "cakisma": sonuc["cakisma"],
                "dogrulama": sonuc
            })

        except Exception as hata:
            rapor["kaynaklar"].append({
                "kaynak": ad,
                "lig_kodu": lig,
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
