# DUNYA VERI MERKEZI V1
# Bagimsiz kalici veri bankasi

import json
import os
from pathlib import Path
from datetime import datetime, timezone

from dogrulama import (
    mac_dogrula,
    mac_anahtari,
    tarih_dogrula,
    kayitlari_dogrula,
    pasif_arsiv_ligi
)

BASE = Path(__file__).resolve().parent
BANKA = BASE / "veri_bankasi.json"


def bos_banka():
    return {
        "surum": "DVM-1.0",
        "ana_sistem_baglantisi": False,
        "gecmis": {},
        "fikstur": {},
        "karantina": {},
        "guncelleme": None
    }


def banka_oku():
    if not BANKA.exists():
        return bos_banka()

    with BANKA.open("r", encoding="utf-8") as f:
        banka = json.load(f)

    if banka.get("ana_sistem_baglantisi") is not False:
        raise RuntimeError("Bagimsiz banka zorunlu")

    for alan in ("gecmis", "fikstur", "karantina"):
        if not isinstance(banka.get(alan), dict):
            raise ValueError("Banka yapisi bozuk: " + alan)

    return banka


def banka_kaydet(banka):
    gecici = BASE / "veri_bankasi.json.tmp"

    banka["guncelleme"] = datetime.now(
        timezone.utc
    ).isoformat()

    with gecici.open("w", encoding="utf-8") as f:
        json.dump(
            banka,
            f,
            ensure_ascii=False,
            indent=2
        )

        f.flush()
        os.fsync(f.fileno())

    os.replace(gecici, BANKA)


def skor(mac):
    return (
        mac.get("ev_gol"),
        mac.get("dep_gol")
    )


def kaynak_ekle(eski, yeni):
    kaynaklar = set(eski.get("kaynaklar", []))

    kaynaklar.add(eski["kaynak"])
    kaynaklar.add(yeni["kaynak"])

    eski["kaynaklar"] = sorted(kaynaklar)


def banka_guncelle(maclar):
    banka = banka_oku()

    izinli = [m for m in maclar if not (isinstance(m, dict) and pasif_arsiv_ligi(m.get("lig_kodu")))]
    kontrol = kayitlari_dogrula(izinli)

    rapor = {
        "pasif_arsiv_reddedilen": len(maclar) - len(izinli),
        "yeni_gecmis": 0,
        "yeni_fikstur": 0,
        "tekrar": kontrol["tekrar"],
        "reddedilen": kontrol["reddedilen"],
        "cakisma": 0,
        "eski_fikstur": 0
    }

    for cakisma in kontrol["cakismalar"]:
        anahtar = cakisma["anahtar"]

        banka["karantina"].setdefault(
            anahtar, []
        ).append(cakisma)

        rapor["cakisma"] += 1

    for mac in kontrol["maclar"]:
        gecerli, hatalar = mac_dogrula(mac)

        if not gecerli:
            rapor["reddedilen"] += 1
            continue

        anahtar = mac_anahtari(mac)

        if anahtar in banka["karantina"]:
            rapor["reddedilen"] += 1
            continue

        durum = mac["durum"].upper()
        eski_kayit = banka["gecmis"].get(anahtar)
        if eski_kayit is None:
            eski_kayit = banka["fikstur"].get(anahtar)

        if (
            eski_kayit
            and eski_kayit.get("sezon")
            and mac.get("sezon")
            and str(eski_kayit["sezon"])[:4] != mac["sezon"][:4]
        ):
            banka["karantina"].setdefault(
                anahtar, []
            ).append({
                "eski": eski_kayit,
                "yeni": mac,
                "neden": "SEZON_CAKISMASI"
            })
            rapor["cakisma"] += 1
            continue
        if anahtar in banka["gecmis"]:
            eski = banka["gecmis"][anahtar]

            if durum == "FINISHED":
                if skor(eski) != skor(mac):
                    banka["karantina"].setdefault(
                        anahtar, []
                    ).append({
                        "eski": eski,
                        "yeni": mac,
                        "neden": "SKOR_CAKISMASI"
                    })

                    rapor["cakisma"] += 1

                else:
                    kaynak_ekle(eski, mac)
                    if not eski.get("sezon") and mac.get("sezon"):
                        eski["sezon"] = mac["sezon"]
                    if (
                        tarih_dogrula(eski["tarih"]) is None
                        and tarih_dogrula(mac["tarih"]) is not None
                    ):
                        eski["tarih"] = mac["tarih"]

                    rapor["tekrar"] += 1
                    

            else:
                rapor["reddedilen"] += 1

            continue

        if durum == "FINISHED":
            banka["gecmis"][anahtar] = mac

            banka["fikstur"].pop(
                anahtar, None
            )

            rapor["yeni_gecmis"] += 1

        elif durum == "SCHEDULED":
            if anahtar in banka["fikstur"]:
                eski = banka["fikstur"][anahtar]

                if tarih_dogrula(eski["tarih"]) != (
                    tarih_dogrula(mac["tarih"])
                ):
                    banka["karantina"].setdefault(
                        anahtar, []
                    ).append({
                        "eski": eski,
                        "yeni": mac,
                        "neden": "TARIH_CAKISMASI"
                    })

                    rapor["cakisma"] += 1

                else:
                    kaynak_ekle(eski, mac)
                    if not eski.get("sezon") and mac.get("sezon"):
                        eski["sezon"] = mac["sezon"]
                    rapor["tekrar"] += 1

            else:
                banka["fikstur"][anahtar] = mac
                rapor["yeni_fikstur"] += 1

    now = datetime.now(timezone.utc)

    for anahtar, mac in list(
        banka["fikstur"].items()
    ):
        if pasif_arsiv_ligi(mac.get("lig_kodu")):
            continue
        tarih = tarih_dogrula(mac["tarih"])

        if tarih is None or tarih <= now:
            del banka["fikstur"][anahtar]
            rapor["eski_fikstur"] += 1

    banka_kaydet(banka)

    rapor["toplam_gecmis"] = len(
        banka["gecmis"]
    )

    rapor["toplam_fikstur"] = len(
        banka["fikstur"]
    )

    rapor["toplam_karantina"] = len(
        banka["karantina"]
    )

    rapor["kullanilabilir_gecmis"] = sum(
        k not in banka["karantina"] and not pasif_arsiv_ligi(m.get("lig_kodu"))
        for k, m in banka["gecmis"].items()
    )

    rapor["kullanilabilir_fikstur"] = sum(
        k not in banka["karantina"] and not pasif_arsiv_ligi(m.get("lig_kodu"))
        for k, m in banka["fikstur"].items()
    )

    return rapor


def banka_ozet():
    banka = banka_oku()

    return {
        "surum": banka["surum"],
        "ana_sistem_baglantisi": False,
        "gecmis": len(banka["gecmis"]),
        "fikstur": len(banka["fikstur"]),
        "karantina": len(banka["karantina"]),
        "guncelleme": banka["guncelleme"]
    }

def banka_kalite_raporu():
    banka = banka_oku()

    rapor = {
        "surum": "DVM-2.1",
        "pasif_arsiv": {},
        "ana_sistem_baglantisi": False,
        "guncelleme": banka.get("guncelleme"),
        "ligler": {},
        "sezonlar": {},
        "kaynaklar": {},
        "sezon_eksik": 0,
        "tarih_hatali": 0,
        "karantina": len(banka["karantina"])
    }

    for alan in ("gecmis", "fikstur"):
        for anahtar, mac in banka[alan].items():
            if anahtar in banka["karantina"]:
                continue

            lig = mac.get("lig_kodu") or "BILINMIYOR"
            if pasif_arsiv_ligi(lig):
                arsiv = rapor["pasif_arsiv"].setdefault(lig, {"gecmis": 0, "fikstur": 0})
                arsiv[alan] += 1
                continue
            sezon = mac.get("sezon") or "BILINMIYOR"
            kaynak = mac.get("kaynak") or "BILINMIYOR"

            bilgi = rapor["ligler"].setdefault(lig, {
                "gecmis": 0,
                "fikstur": 0,
                "sezon_eksik": 0,
                "en_eski": None,
                "en_yeni": None
            })

            bilgi[alan] += 1

            if sezon == "BILINMIYOR":
                rapor["sezon_eksik"] += 1
                bilgi["sezon_eksik"] += 1

            sezon_bilgi = rapor["sezonlar"].setdefault(
                sezon, {"gecmis": 0, "fikstur": 0}
            )
            sezon_bilgi[alan] += 1

            kaynak_bilgi = rapor["kaynaklar"].setdefault(
                kaynak, {"gecmis": 0, "fikstur": 0}
            )
            kaynak_bilgi[alan] += 1

            tarih = tarih_dogrula(
                mac.get("tarih"),
                sadece_tarih=(alan == "gecmis")
            )

            if tarih is None:
                rapor["tarih_hatali"] += 1
                continue

            if isinstance(tarih, datetime):
                tarih = tarih.date()

            gun = tarih.isoformat()

            if bilgi["en_eski"] is None or gun < bilgi["en_eski"]:
                bilgi["en_eski"] = gun

            if bilgi["en_yeni"] is None or gun > bilgi["en_yeni"]:
                bilgi["en_yeni"] = gun

    return rapor


if __name__ == "__main__":
    print(json.dumps(
        banka_ozet(),
        ensure_ascii=False,
        indent=2
    ))
