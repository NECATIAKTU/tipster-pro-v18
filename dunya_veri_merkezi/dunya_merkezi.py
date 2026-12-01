# DUNYA VERI MERKEZI V2.1
# Bagimsiz veri merkezi yonetim motoru

import json
import argparse
import os
from pathlib import Path
from datetime import datetime, timezone

from kaynaklar import tum_kaynaklari_kontrol
from dogrulama import kayitlari_dogrula, pasif_arsiv_ligi, PASIF_ARSIV_LIGLERI

from veri_toplayici import (
    openligadb_maclari,
    openfootball_maclari,
    football_data_maclari
)

from veri_bankasi import (
    banka_guncelle,
    banka_ozet
)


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

        f.flush()
        os.fsync(f.fileno())

    os.replace(gecici, dosya)


def guvenlik_kontrol(harita):
    alanlar = (
        "aktif",
        "ana_sistem_baglantisi",
        "otomatik_aktivasyon",
        "ucretli_kaynak"
    )

    for alan in alanlar:
        if harita.get(alan) is not False:
            raise RuntimeError(
                "Guvenlik ayari hatali: " + alan
            )


def ligleri_kontrol():
    harita = json_oku(LIG_HARITASI)

    guvenlik_kontrol(harita)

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

    eslestirmeler = harita.get(
        "kaynak_eslestirmeleri", {}
    )

    if not isinstance(eslestirmeler, dict):
        raise ValueError("Gecersiz kaynak haritasi")

    if set(harita.get("pasif_arsiv_ligleri", [])) != PASIF_ARSIV_LIGLERI:
        raise ValueError("Pasif arsiv politikasi uyumsuz")

    for kod, kaynaklar in eslestirmeler.items():
        if pasif_arsiv_ligi(kod):
            raise ValueError("Pasif arsiv kaynak eslestirmesi: " + kod)
        if kod not in kodlar:
            raise ValueError("Haritada olmayan lig: " + kod)
        if not isinstance(kaynaklar, list):
            raise ValueError("Gecersiz kaynak listesi")

        for kaynak in kaynaklar:
            if kaynak.get("aktif") is not False:
                raise RuntimeError(
                    "Onaysiz aktif kaynak: " + kod
                )

    return {
        "toplam_lig": len(ligler),
        "toplam_ulke": len({
            lig["ulke"] for lig in ligler
        }),
        "aday_ligler": [l for l in ligler if not pasif_arsiv_ligi(l["kod"])],
        "pasif_arsiv_ligleri": sorted(PASIF_ARSIV_LIGLERI),
        "aktif_lig": 0,
        "eslestirilen_lig": len(
            kodlar.intersection(eslestirmeler)
        ),
        "eslestirme_bekleyen": sorted(
            kodlar.difference(eslestirmeler).difference(PASIF_ARSIV_LIGLERI)
        ),
        "pilot_lig": len(eslestirmeler),
        "durum": "BAGIMSIZ_TEST"
    }


def kaynak_maclarini_al(kod, kaynak):
    if pasif_arsiv_ligi(kod):
        raise PermissionError("Pasif arsiv ligi")
    ad = kaynak["kaynak"]

    if ad == "OpenLigaDB":
        return openligadb_maclari(
            kaynak["kaynak_kodu"],
            kaynak["sezon"],
            kod
        )

    if ad in ("OpenFootball", "OpenFootball-Europe"):
        return openfootball_maclari(
            kaynak["sezon"],
            kaynak["dosya"],
            kod,
            kaynak["saat_dilimi"],
            avrupa=(ad == "OpenFootball-Europe")
        )

    if ad == "Football-Data":
        return football_data_maclari(
            kaynak["dosya"],
            kod,
            kaynak["saat_dilimi"]
        )

    raise ValueError("Bilinmeyen kaynak: " + ad)


def pilot_verileri_topla():
    ligleri_kontrol()
    harita = json_oku(LIG_HARITASI)
    guvenlik_kontrol(harita)

    maclar = []
    raporlar = []
    saat_bekleyenler = []

    eslestirmeler = harita.get(
        "kaynak_eslestirmeleri", {}
    )

    for kod, kaynaklar in eslestirmeler.items():
        for kaynak in kaynaklar:

            if kaynak.get("aktif") is not False:
                raise RuntimeError(
                    "Onaysiz kaynak aktivasyonu"
                )

            ad = kaynak["kaynak"]
            if ad == "Football-Data":
                if os.getenv("DVM_FOOTBALL_DATA_IZIN") != "1":
                    raporlar.append({
                        "lig_kodu": kod,
                        "kaynak": ad,
                        "durum": "INDIRME_IZNI_BEKLIYOR",
                        "gecmis": 0,
                        "fikstur": 0,
                        "aktif": False
                    })
                    continue
            try:
                sonuc = kaynak_maclarini_al(
                    kod, kaynak
                )

                kayitlar = sonuc["maclar"]

                gecmis = sum(
                    m["durum"] == "FINISHED"
                    for m in kayitlar
                )

                fikstur = sum(
                    m["durum"] == "SCHEDULED"
                    for m in kayitlar
                )

                saat_bekleyenler.extend(
                    sonuc.get("tarihli_skorlar", [])
                )

                durum = "VERI_YOK"

                if gecmis and fikstur:
                    durum = "GECMIS_VE_FIKSTUR_VAR"
                elif gecmis:
                    durum = "SADECE_GECMIS_VAR"
                elif fikstur:
                    durum = "SADECE_FIKSTUR_VAR"
                elif sonuc.get("saat_bekleyen", 0):
                    durum = "SAAT_DOGRULAMA_BEKLIYOR"

              # Saat onayi olmayan kaynaktan
                # sadece gecmis skorlar alinir.
                saat_onayi_bekliyor = (
                    kaynak.get("durum")
                    == "SAAT_DILIMI_DOGRULAMA_BEKLIYOR"
                )

                kabul_baslangic = len(maclar)
                if saat_onayi_bekliyor:
                    for mac in kayitlar:
                        if mac["durum"] == "FINISHED":
                            gecmis_mac = dict(mac)
                            gecmis_mac["tarih"] = (
                                mac.get("yerel_tarih") or str(mac["tarih"])[:10]
                            )
                            maclar.append(gecmis_mac)
                else:
                    maclar.extend(m for m in kayitlar if not kaynak.get("sadece_gecmis") or m["durum"] == "FINISHED")

                kabul = maclar[kabul_baslangic:]
                raporlar.append({
                    "lig_kodu": kod,
                    "kaynak": ad,
                    "durum": durum,
                    "gecmis": gecmis,
                    "fikstur": fikstur,
                    "bankaya_aday_gecmis": sum(m["durum"] == "FINISHED" for m in kabul),
                    "bankaya_aday_fikstur": sum(m["durum"] == "SCHEDULED" for m in kabul),
                    "saat_bekleyen": sonuc.get(
                        "saat_bekleyen", 0
                    ),
                    "eski_fikstur": sonuc.get(
                        "eski_fikstur", 0
                    ),
                    "reddedilen": sonuc.get(
                        "reddedilen", 0
                    ),
                    "cakisma": sonuc.get(
                        "cakisma", 0
                    ),
                    "saat_dilimi_bekliyor": (
                        saat_onayi_bekliyor
                    ),
                    "aktif": False
                })

            except Exception as hata:
                raporlar.append({
                    "lig_kodu": kod,
                    "kaynak": ad,
                    "durum": "KAYNAK_HATASI",
                    "hata": str(hata),
                    "aktif": False
                })

    return maclar, raporlar, saat_bekleyenler


def veri_merkezi_calistir(pilot=False):
    print("DUNYA VERI MERKEZI V2.1")
    print("Ana sisteme baglanti yok")

    lig_raporu = ligleri_kontrol()
    kaynak_raporu = tum_kaynaklari_kontrol()

    kaynaklar = kaynak_raporu["kaynaklar"]

    erisilebilir = sum(
        k["durum"] == "ERISIM_VAR"
        for k in kaynaklar
    )

    rapor = {
        "surum": "DVM-2.1",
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
            "durum": "PILOT_BEKLIYOR"
        }
    }

    if pilot:
        maclar, pilot_rapor, saat_bekleyen = (
            pilot_verileri_topla()
        )

        rapor["pilot_raporu"] = pilot_rapor

        if maclar:
            banka_raporu = banka_guncelle(maclar)
        else:
            banka_raporu = {
                "durum": "YENI_VERI_YOK"
            }

        rapor["veri_bankasi"] = banka_raporu

        rapor["mac_verisi"] = {
            "durum": "PILOT_TAMAMLANDI",
            "toplanan_kayit": len(maclar),
            "saat_bekleyen": len(saat_bekleyen)
        }

        json_kaydet(
            BASE / "saat_bekleyen_skorlar.json",
            saat_bekleyen
        )

    rapor["banka_ozeti"] = banka_ozet()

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

    grup = parser.add_mutually_exclusive_group()

    grup.add_argument(
        "--mac-dosyasi",
        type=Path,
        default=None
    )

    grup.add_argument(
        "--pilot",
        action="store_true"
    )

    args = parser.parse_args()

    if args.mac_dosyasi is not None:
        mac_verisini_kontrol(args.mac_dosyasi)
    else:
        veri_merkezi_calistir(
            pilot=args.pilot
        )


if __name__ == "__main__":
    main()
