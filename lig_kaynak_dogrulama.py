import argparse
import json
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

BASE = (
    "https://site.api.espn.com/apis/site/v2/"
    "sports/soccer/{}/scoreboard"
)

ADAYLAR = {
    "por.2": "Portekiz Liga 2",
    "ned.2": "Hollanda Eerste Divisie",
    "bel.2": "Belcika Challenger Pro League",
    "aut.2": "Avusturya 2 Liga",
    "sui.2": "Isvicre Challenge League",
    "den.2": "Danimarka First Division",
    "swe.2": "Isvec Superettan",
    "nor.2": "Norvec First Division",
    "fin.1": "Finlandiya Veikkausliiga",
    "rou.1": "Romanya SuperLiga",
    "cze.1": "Cekya First League",
    "cro.1": "Hirvatistan HNL",
    "srb.1": "Sirbistan SuperLiga",
    "hun.1": "Macaristan NB I",
    "isl.1": "Izlanda Premier League",
    "jpn.2": "Japonya J2 League",
    "kor.1": "Guney Kore K League 1",
    "kor.2": "Guney Kore K League 2",
    "chn.2": "Cin League One",
    "ksa.1": "Suudi Arabistan Pro League",
    "ind.1": "Hindistan Super League",
    "tha.1": "Tayland League 1",
    "idn.1": "Endonezya Super League",
    "bra.2": "Brezilya Serie B",
    "arg.2": "Arjantin Primera Nacional",
    "usa.2": "ABD USL Championship",
    "mex.2": "Meksika Expansion MX",
    "chi.1": "Sili Primera Division",
    "uru.1": "Uruguay Primera Division",
    "ecu.1": "Ekvador Serie A",
    "per.1": "Peru Liga 1",
    "par.1": "Paraguay Primera Division",
    "bol.1": "Bolivya Primera Division",
    "ven.1": "Venezuela Liga FUTVE",
    "egy.1": "Misir Premier League",
    "mar.1": "Fas Botola",
    "tun.1": "Tunus Ligue 1",
    "alg.1": "Cezayir Ligue 1",
    "aus.2": "Avustralya Alt Lig",
    "aus.w.1": "Avustralya A-League Women"
}


def veri_al(kod, baslangic, bitis):
    from urllib.error import HTTPError

    if not re.fullmatch(r"[a-z0-9.]+", kod):
        raise ValueError("Gecersiz lig kodu")

    maclar = {}
    ligler = {}
    hatalar = []
    basarili = 0

    gun = baslangic.date()
    son = bitis.date()

    while gun <= son:
        url = BASE.format(kod) + "?" + urlencode({
            "dates": gun.strftime("%Y%m%d"),
            "limit": 500
        })

        req = Request(
            url,
            headers={
                "User-Agent": "Mozilla/5.0",
                "Accept": "application/json"
            }
        )

        try:
            with urlopen(req, timeout=15) as response:
                data = json.load(response)

            if not isinstance(data, dict):
                raise ValueError("Gecersiz JSON")

            if not isinstance(data.get("events"), list):
                raise ValueError("Events listesi yok")

            basarili += 1

            for lig in data.get("leagues", []):
                if lig.get("slug"):
                    ligler[lig["slug"]] = lig

            for mac in data["events"]:
                if mac.get("id"):
                    maclar[str(mac["id"])] = mac

        except HTTPError as exc:
            detay = exc.read(300).decode(
                "utf-8", errors="replace"
            )
            hata = f"HTTP {exc.code}: {detay}"
            hatalar.append(hata)

            if exc.code in (400, 404, 429):
                raise ValueError(f"{kod}: {hata}")

        except Exception as exc:
            hatalar.append(str(exc))

            if basarili == 0 and len(hatalar) >= 3:
                raise ValueError(
                    f"{kod}: {hatalar[-1]}"
                )

        gun += timedelta(days=1)

    if not basarili:
        raise ValueError(
            hatalar[-1] if hatalar else "Veri yok"
        )

    if hatalar:
        raise ValueError(
            f"{kod}: Eksik tarama: {hatalar[0]}"
        )

    return {
        "events": list(maclar.values()),
        "leagues": list(ligler.values())
    }


def mac_gecerli(mac):
    try:
        takimlar = mac["competitions"][0]["competitors"]

        ev = next(
            t for t in takimlar
            if t["homeAway"] == "home"
        )

        dep = next(
            t for t in takimlar
            if t["homeAway"] == "away"
        )

        return bool(
            mac["id"]
            and mac["date"]
            and ev["team"]["displayName"]
            and dep["team"]["displayName"]
        )

    except (KeyError, TypeError, IndexError, StopIteration):
        return False


def skor_gecerli(mac):
    try:
        if not mac["status"]["type"]["completed"]:
            return False

        if not mac_gecerli(mac):
            return False

        takimlar = mac["competitions"][0]["competitors"]

        return len(takimlar) == 2 and all(
            int(t["score"]) >= 0
            for t in takimlar
        )

    except (KeyError, TypeError, ValueError, IndexError):
        return False


def lig_dogrula(kod, ad, now, fetch=veri_al):
    sonuc = {
        "lig_kodu": kod,
        "lig": ad,
        "durum": "DOGRULANMADI",
        "gecmis_mac": 0,
        "gelecek_mac": 0,
        "kaynak_lig_adi": None,
        "aktif_edildi": False,
        "hata": None
    }

    try:
        gecmis = fetch(
            kod,
            now - timedelta(days=30),
            now
        )

        gelecek = fetch(
            kod,
            now,
            now + timedelta(days=14)
        )

        ligler = gecmis.get("leagues") or gelecek.get(
            "leagues", []
        )

        for lig in ligler:
            if lig.get("slug") == kod:
                sonuc["kaynak_lig_adi"] = lig.get("name")
                break

        if not sonuc["kaynak_lig_adi"]:
            sonuc["durum"] = "LIG_KIMLIGI_DOGRULANMADI"
            return sonuc

        eski = {
            str(m["id"]): m
            for m in gecmis["events"]
            if skor_gecerli(m)
        }

        yeni = {}

        for mac in gelecek["events"]:
            if not mac_gecerli(mac):
                continue

            try:
                baslama = datetime.fromisoformat(
                    mac["date"].replace("Z", "+00:00")
                )

                if baslama <= now:
                    continue

                if mac["status"]["type"]["state"] != "pre":
                    continue

                yeni[str(mac["id"])] = mac

            except (KeyError, TypeError, ValueError):
                continue

        sonuc["gecmis_mac"] = len(eski)
        sonuc["gelecek_mac"] = len(yeni)

        if eski and yeni:
            sonuc["durum"] = "KAYNAK_ERISIMI_VAR"

        elif eski:
            sonuc["durum"] = "SADECE_GECMIS_VAR"

        elif yeni:
            sonuc["durum"] = "SADECE_FIKSTUR_VAR"

        else:
            sonuc["durum"] = "VERI_BULUNAMADI"

    except Exception as exc:
        sonuc["durum"] = "KAYNAK_HATASI"
        sonuc["hata"] = str(exc)

    return sonuc


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--cikti",
        default="lig_kaynak_raporu.json"
    )

    parser.add_argument(
        "--limit",
        type=int,
        default=len(ADAYLAR)
    )

    args = parser.parse_args()

    if not 1 <= args.limit <= len(ADAYLAR):
        parser.error("Gecersiz tarama limiti")

    now = datetime.now(timezone.utc)
    sonuclar = []

    for kod, ad in list(ADAYLAR.items())[:args.limit]:
        sonuc = lig_dogrula(kod, ad, now)
        sonuclar.append(sonuc)

        print(kod, sonuc["durum"])
        time.sleep(0.5)

    rapor = {
        "surum": "LIG KAYNAK DOGRULAMA V1",
        "tarih_utc": now.isoformat(),
        "aday_sayisi": len(ADAYLAR),
        "taranan": len(sonuclar),
        "erisim_var": sum(
            s["durum"] == "KAYNAK_ERISIMI_VAR"
            for s in sonuclar
        ),
        "otomatik_aktivasyon": False,
        "ana_motor_degisti": False,
        "ligler": sonuclar
    }

    with Path(args.cikti).open(
        "x", encoding="utf-8"
    ) as f:
        json.dump(
            rapor, f,
            ensure_ascii=False,
            indent=2
        )


if __name__ == "__main__":
    main()
