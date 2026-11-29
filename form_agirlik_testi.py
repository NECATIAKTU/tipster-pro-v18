import argparse
import csv
import json
from collections import defaultdict
from datetime import datetime
from itertools import groupby
from pathlib import Path

from gol_modeli import bos_takim, mac_analizi

AGIRLIKLAR = [0.0, 0.10, 0.25, 0.40, 0.50]
GOL_CIZGILERI = [1.5, 2.5, 3.5, 4.5, 5.5, 6.5]


def takim_guncelle(takim, atilan, yenilen, saha):
    takim["mac"] += 1
    takim["attigi"] += atilan
    takim["yedigi"] += yenilen

    takim[f"{saha}_mac"] += 1
    takim[f"{saha}_attigi"] += atilan
    takim[f"{saha}_yedigi"] += yenilen

    takim["son_maclar"].append((atilan, yenilen))
    takim["son_maclar"] = takim["son_maclar"][-5:]


def karsilastir(maclar):
    takimlar = defaultdict(bos_takim)
    rapor = {}

    for agirlik in AGIRLIKLAR:
        rapor[str(agirlik)] = {
            str(cizgi): {
                "mac": 0,
                "brier_toplam": 0.0
            }
            for cizgi in GOL_CIZGILERI
        }

    maclar = sorted(maclar)

    for tarih, grup in groupby(
        maclar, key=lambda m: m[0]
    ):
        gunluk = list(grup)

        for _, ev, dep, hg, ag in gunluk:
            if min(
                takimlar[ev]["mac"],
                takimlar[dep]["mac"]
            ) < 5:
                continue

            tahminler = {}

            for agirlik in AGIRLIKLAR:
                tahminler[agirlik] = mac_analizi(
                    ev, dep, takimlar,
                    form_agirligi=agirlik
                )

            for agirlik, sonuc in tahminler.items():
                for cizgi in GOL_CIZGILERI:
                    p = sonuc[f"{cizgi}_ust"] / 100

                    if not 0 <= p <= 1:
                        raise ValueError(
                            "Gecersiz olasilik"
                        )

                    gercek = int(hg + ag > cizgi)

                    r = rapor[str(agirlik)][str(cizgi)]

                    r["mac"] += 1
                    r["brier_toplam"] += (
                        p - gercek
                    ) ** 2

        for _, ev, dep, hg, ag in gunluk:
            takim_guncelle(
                takimlar[ev], hg, ag, "ev"
            )
            takim_guncelle(
                takimlar[dep], ag, hg, "dep"
            )

    for agirlik in rapor:
        for cizgi in rapor[agirlik]:
            r = rapor[agirlik][cizgi]

            r["brier"] = (
                round(
                    r["brier_toplam"] / r["mac"], 6
                )
                if r["mac"] else None
            )

    return {
        "varsayilan_form_agirligi": 0.25,
        "otomatik_model_degisti": False,
        "sonuclar": rapor
    }


def csv_oku(dosya):
    maclar = []
    gorulen = set()

    with open(
        dosya, encoding="utf-8-sig", newline=""
    ) as f:
        for r in csv.DictReader(f):
            try:
                tarih = None

                for fmt in (
                    "%d/%m/%Y",
                    "%d/%m/%y",
                    "%Y-%m-%d"
                ):
                    try:
                        tarih = datetime.strptime(
                            r["Date"], fmt
                        ).date()
                        break
                    except ValueError:
                        continue

                if tarih is None:
                    continue

                ev = r["HomeTeam"].strip()
                dep = r["AwayTeam"].strip()
                hg = int(r["FTHG"])
                ag = int(r["FTAG"])

                if not ev or not dep or ev == dep:
                    continue

                if min(hg, ag) < 0:
                    continue

                key = (tarih, ev, dep)

                if key in gorulen:
                    continue

                gorulen.add(key)
                maclar.append(
                    (tarih, ev, dep, hg, ag)
                )

            except (
                KeyError, ValueError, TypeError
            ):
                continue

    return maclar

def banka_oku(dosya):
    veri = json.loads(
        Path(dosya).read_text(encoding="utf-8")
    )

    ligler = defaultdict(list)
    gorulen = set()

    for r in veri["maclar"]:
        try:
            lig = r["lig_kodu"]
            key = (lig, str(r["id"]))
            tarih = datetime.fromisoformat(
                r["tarih"].replace("Z", "+00:00")
            ).date()

            ev = r["ev_sahibi"].strip()
            dep = r["deplasman"].strip()
            hg = int(r["ev_gol"])
            ag = int(r["dep_gol"])

            if key in gorulen:
                continue

            if not lig or not ev or not dep or ev == dep:
                continue

            if min(hg, ag) < 0:
                continue

            gorulen.add(key)
            ligler[lig].append(
                (tarih, ev, dep, hg, ag)
            )

        except (KeyError, ValueError, TypeError, AttributeError):
            continue

    return dict(ligler)
def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--girdi", required=True)
    parser.add_argument(
        "--cikti",
        default="form_agirlik_raporu.json"
    )
    args = parser.parse_args()

    if Path(args.girdi).suffix.lower() == ".json":
        ligler = banka_oku(args.girdi)
    else:
        ligler = {"CSV": csv_oku(args.girdi)}

    if not any(ligler.values()):
        raise ValueError("Gecmis mac bulunamadi")

    rapor = {
        "varsayilan_form_agirligi": 0.25,
        "otomatik_model_degisti": False,
        "lig_sayisi": len(ligler),
        "ligler": {
            lig: karsilastir(maclar)
            for lig, maclar in ligler.items()
        }
    }

    with Path(args.cikti).open(
        "x", encoding="utf-8"
    ) as f:
        json.dump(
            rapor, f,
            ensure_ascii=False, indent=2
        )

    print("Form agirlik raporu hazir")


if __name__ == "__main__":
    main()
