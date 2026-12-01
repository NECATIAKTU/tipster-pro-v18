# DUNYA VERI MERKEZI V1
# Bagimsiz guvenlik ve uyumluluk testleri

import unittest
import tempfile
from pathlib import Path
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import kaynaklar
import veri_bankasi
import veri_toplayici
import dunya_merkezi

from dogrulama import (
    mac_dogrula,
    mac_anahtari,
    kayitlari_dogrula
)


def ornek_mac(durum="FINISHED"):
    now = datetime.now(timezone.utc)

    bitmis = durum == "FINISHED"

    tarih = (
        now - timedelta(days=2)
        if bitmis
        else now + timedelta(days=2)
    )

    return {
        "lig_kodu": "test.1",
        "ev_sahibi": "Test Takim A",
        "deplasman": "Test Takim B",
        "tarih": tarih.isoformat(),
        "ev_gol": 3 if bitmis else None,
        "dep_gol": 2 if bitmis else None,
        "durum": durum,
        "kaynak": "TEST"
    }


class DunyaMerkeziTest(unittest.TestCase):

    def setUp(self):
        self.gecici = tempfile.TemporaryDirectory()
        self.addCleanup(self.gecici.cleanup)

        klasor = Path(self.gecici.name)

        self.patch_base = patch.object(
            veri_bankasi, "BASE", klasor
        )

        self.patch_banka = patch.object(
            veri_bankasi,
            "BANKA",
            klasor / "veri_bankasi.json"
        )

        self.patch_base.start()
        self.addCleanup(self.patch_base.stop)

        self.patch_banka.start()
        self.addCleanup(self.patch_banka.stop)

    def test_01_lig_haritasi(self):
        sonuc = dunya_merkezi.ligleri_kontrol()

        self.assertEqual(
            sonuc["toplam_lig"], 52
        )

        self.assertEqual(
            sonuc["aktif_lig"], 0
        )

    def test_02_kaynaklar(self):
        self.assertGreaterEqual(
            len(kaynaklar.KAYNAKLAR), 3
        )

        for kaynak in kaynaklar.KAYNAKLAR.values():
            self.assertFalse(kaynak["ucretli"])

    def test_03_gecerli_skor(self):
        gecerli, hata = mac_dogrula(ornek_mac())
        self.assertTrue(gecerli, hata)

    def test_04_negatif_skor(self):
        mac = ornek_mac()
        mac["ev_gol"] = -1

        self.assertFalse(mac_dogrula(mac)[0])

    def test_05_eksik_takim(self):
        mac = ornek_mac()
        mac["ev_sahibi"] = ""

        self.assertFalse(mac_dogrula(mac)[0])

    def test_06_ayni_takim(self):
        mac = ornek_mac()
        mac["deplasman"] = mac["ev_sahibi"]

        self.assertFalse(mac_dogrula(mac)[0])

    def test_07_hatali_tarih(self):
        mac = ornek_mac()
        mac["tarih"] = "YANLIS"

        self.assertFalse(mac_dogrula(mac)[0])

    def test_08_gecerli_fikstur(self):
        mac = ornek_mac("SCHEDULED")

        self.assertTrue(mac_dogrula(mac)[0])

    def test_09_fiksturde_skor(self):
        mac = ornek_mac("SCHEDULED")
        mac["ev_gol"] = 2

        self.assertFalse(mac_dogrula(mac)[0])

    def test_10_cift_kayit(self):
        mac = ornek_mac()

        sonuc = kayitlari_dogrula(
            [mac, dict(mac)]
        )

        self.assertEqual(sonuc["gecerli"], 1)
        self.assertEqual(sonuc["tekrar"], 1)

    def test_11_skor_cakismasi(self):
        mac = ornek_mac()
        yeni = dict(mac)
        yeni["ev_gol"] = 4

        sonuc = kayitlari_dogrula(
            [mac, yeni]
        )

        self.assertEqual(sonuc["gecerli"], 0)
        self.assertEqual(sonuc["cakisma"], 1)

    def test_12_gecmis_kaydi(self):
        sonuc = veri_bankasi.banka_guncelle(
            [ornek_mac()]
        )

        self.assertEqual(
            sonuc["toplam_gecmis"], 1
        )

    def test_13_banka_tekrar_kaydi(self):
        mac = ornek_mac()

        veri_bankasi.banka_guncelle([mac])

        sonuc = veri_bankasi.banka_guncelle(
            [dict(mac)]
        )

        self.assertEqual(
            sonuc["toplam_gecmis"], 1
        )

    def test_14_eski_skor_koruma(self):
        mac = ornek_mac()

        veri_bankasi.banka_guncelle([mac])

        yeni = dict(mac)
        yeni["ev_gol"] = 9

        sonuc = veri_bankasi.banka_guncelle(
            [yeni]
        )

        banka = veri_bankasi.banka_oku()
        anahtar = mac_anahtari(mac)

        self.assertEqual(
            banka["gecmis"][anahtar]["ev_gol"],
            3
        )

        self.assertEqual(
            sonuc["toplam_karantina"], 1
        )

        self.assertEqual(
            sonuc["kullanilabilir_gecmis"], 0
        )

    def test_15_fikstur_kaydi(self):
        sonuc = veri_bankasi.banka_guncelle(
            [ornek_mac("SCHEDULED")]
        )

        self.assertEqual(
            sonuc["toplam_fikstur"], 1
        )

    def test_16_ana_sistem_kapali(self):
        banka = veri_bankasi.bos_banka()

        self.assertFalse(
            banka["ana_sistem_baglantisi"]
        )


class IndirmeGuvenlikTestleri(unittest.TestCase):

    def test_17_gecmis_dosyasi_yok(self):
        import indirme_kontrol as ik

        with tempfile.TemporaryDirectory() as klasor:
            dosya = Path(klasor) / "gecmis.json"

            with patch.object(ik, "KAYIT", dosya):
                self.assertFalse(
                    ik.indirme_uygun("football_data")
                )

    def test_18_haftalik_sinir(self):
        import indirme_kontrol as ik

        with tempfile.TemporaryDirectory() as klasor:
            dosya = Path(klasor) / "gecmis.json"
            dosya.write_text("{}", encoding="utf-8")

            with patch.object(ik, "KAYIT", dosya):
                self.assertTrue(
                    ik.indirme_uygun("football_data")
                )

                ik.indirme_kaydet("football_data")

                self.assertFalse(
                    ik.indirme_uygun("football_data")
                )

    def test_19_bozuk_gecmis(self):
        import indirme_kontrol as ik

        with tempfile.TemporaryDirectory() as klasor:
            dosya = Path(klasor) / "gecmis.json"
            dosya.write_text("BOZUK", encoding="utf-8")

            with patch.object(ik, "KAYIT", dosya):
                self.assertFalse(
                    ik.indirme_uygun("football_data")
                )

    def test_20_indirme_siniri_kilidi(self):
        with patch("indirme_kontrol.indirme_uygun", return_value=False):
            with patch.object(veri_toplayici, "urlopen") as ag:
                with self.assertRaisesRegex(PermissionError, "Haftalik"):
                    veri_toplayici.veri_getir(
                        "https://www.football-data.co.uk/new/ROU.csv"
                    )
                ag.assert_not_called()

    def test_21_indirme_izni_kapali(self):
        with patch("indirme_kontrol.indirme_uygun", return_value=True):
            with patch.object(veri_toplayici, "urlopen") as ag:
                with self.assertRaisesRegex(PermissionError, "kapali"):
                    veri_toplayici.veri_getir(
                        "https://www.football-data.co.uk/new/ROU.csv"
                    )
                ag.assert_not_called()
    def test_22_gecerli_sezon(self):
        from dogrulama import sezon_dogrula

        self.assertTrue(sezon_dogrula("2026"))
        self.assertTrue(sezon_dogrula("2026-27"))

    def test_23_gecersiz_sezon(self):
        from dogrulama import sezon_dogrula

        self.assertFalse(sezon_dogrula("2026-29"))
        self.assertFalse(sezon_dogrula("BOZUK"))
        self.assertFalse(sezon_dogrula(None))

    def test_24_sezon_cakismasi(self):
        eski = ornek_mac()
        yeni = dict(eski)

        eski["sezon"] = "2025-26"
        yeni["sezon"] = "2026-27"

        sonuc = kayitlari_dogrula([eski, yeni])

        self.assertEqual(sonuc["cakisma"], 1)
        self.assertEqual(sonuc["gecerli"], 0)
    def test_27_kalite_raporu(self):
        banka = veri_bankasi.bos_banka()
        mac = ornek_mac()
        mac["sezon"] = "2026-27"
        banka["gecmis"]["test"] = mac

        with patch.object(veri_bankasi, "banka_oku", return_value=banka):
            rapor = veri_bankasi.banka_kalite_raporu()

        self.assertEqual(rapor["sezon_eksik"], 0)
        self.assertEqual(rapor["sezonlar"]["2026-27"]["gecmis"], 1)
        self.assertEqual(rapor["ligler"][mac["lig_kodu"]]["gecmis"], 1)

    def test_28_eksik_sezon(self):
        banka = veri_bankasi.bos_banka()
        mac = ornek_mac()
        mac.pop("sezon", None)
        banka["gecmis"]["test"] = mac

        with patch.object(veri_bankasi, "banka_oku", return_value=banka):
            rapor = veri_bankasi.banka_kalite_raporu()

        self.assertEqual(rapor["sezon_eksik"], 1)

    def test_29_karantina_kalite_kontrolu(self):
        banka = veri_bankasi.bos_banka()
        banka["gecmis"]["test"] = ornek_mac()
        banka["karantina"]["test"] = []

        with patch.object(veri_bankasi, "banka_oku", return_value=banka):
            rapor = veri_bankasi.banka_kalite_raporu()

        self.assertEqual(rapor["karantina"], 1)
        self.assertEqual(rapor["ligler"], {})
    def test_25_sezon_uyumlulugu(self):
        eski = ornek_mac()
        yeni = dict(eski)

        eski["sezon"] = "2026"
        yeni["sezon"] = "2026-27"

        sonuc = kayitlari_dogrula([eski, yeni])

        self.assertEqual(sonuc["cakisma"], 0)
        self.assertEqual(sonuc["gecerli"], 1)

    def test_26_kalici_banka_sezon_cakismasi(self):
        eski = ornek_mac()
        yeni = dict(eski)

        eski["sezon"] = "2025-26"
        yeni["sezon"] = "2026-27"

        with tempfile.TemporaryDirectory() as klasor:
            dosya = Path(klasor) / "veri_bankasi.json"

            with patch.object(veri_bankasi, "BASE", Path(klasor)):
                with patch.object(veri_bankasi, "BANKA", dosya):
                    veri_bankasi.banka_guncelle([eski])
                    sonuc = veri_bankasi.banka_guncelle([yeni])

                    self.assertEqual(sonuc["cakisma"], 1)
                    self.assertEqual(sonuc["toplam_gecmis"], 1)
                    self.assertEqual(sonuc["toplam_karantina"], 1)


class PasifArsivTest(unittest.TestCase):
    def test_30_harita(self):
        r = dunya_merkezi.ligleri_kontrol()
        self.assertEqual(len(r["aday_ligler"]), 49)
        self.assertEqual(r["pilot_lig"], 19)
        self.assertEqual(set(r["pasif_arsiv_ligleri"]), {"rou.1", "rus.1", "fin.1"})

    def test_31_ag_kilidi(self):
        with patch.object(veri_toplayici, "veri_getir") as ag:
            for lig in ("rou.1", "rus.1", "fin.1"):
                with self.assertRaises(PermissionError):
                    veri_toplayici.football_data_maclari("X.csv", lig, "UTC")
                with self.assertRaises(PermissionError):
                    veri_toplayici.openfootball_maclari("2026-27", "x.json", lig, "UTC")
                with self.assertRaises(PermissionError):
                    veri_toplayici.openligadb_maclari("bl1", 2026, lig)
            ag.assert_not_called()

    def test_32_banka_koruma(self):
        import copy
        banka = veri_bankasi.bos_banka()
        mac = dict(ornek_mac(), lig_kodu="rou.1")
        banka["gecmis"][mac_anahtari(mac)] = mac
        once = copy.deepcopy(banka)
        yeni = dict(mac, ev_gol=99)
        with patch.object(veri_bankasi, "banka_oku", return_value=banka):
            with patch.object(veri_bankasi, "banka_kaydet"):
                r = veri_bankasi.banka_guncelle([yeni])
        self.assertEqual(banka, once)
        self.assertEqual(r["pasif_arsiv_reddedilen"], 1)
        self.assertEqual(r["kullanilabilir_gecmis"], 0)

    def test_33_kalite_ayrimi(self):
        banka = veri_bankasi.bos_banka()
        banka["gecmis"]["a"] = dict(ornek_mac(), lig_kodu="fin.1")
        with patch.object(veri_bankasi, "banka_oku", return_value=banka):
            r = veri_bankasi.banka_kalite_raporu()
        self.assertEqual(r["pasif_arsiv"]["fin.1"]["gecmis"], 1)
        self.assertEqual(r["ligler"], {})
        self.assertEqual(r["sezon_eksik"], 0)

    def test_34_yonetim_kilidi(self):
        with patch.object(dunya_merkezi, "football_data_maclari") as ag:
            with self.assertRaises(PermissionError):
                dunya_merkezi.kaynak_maclarini_al("rus.1", {"kaynak": "Football-Data"})
            ag.assert_not_called()

    def test_35_kaynak_indirme_kilidi(self):
        with patch.dict("os.environ", {"DVM_FOOTBALL_DATA_IZIN": "1"}):
            with patch.object(kaynaklar, "urlopen") as ag:
                r = kaynaklar.kaynak_kontrol("football_data", kaynaklar.KAYNAKLAR["football_data"])
                ag.assert_not_called()
        self.assertEqual(r["durum"], "INDIRME_IZNI_BEKLIYOR")

class GenislemeTest(unittest.TestCase):
    def test_36_gecmis_kaynaklari(self):
        h = dunya_merkezi.json_oku(dunya_merkezi.LIG_HARITASI)
        for lig in ("eng.3", "eng.4", "sco.1", "esp.2", "ita.2", "fra.2"):
            k = h["kaynak_eslestirmeleri"][lig][0]
            self.assertTrue(k["sadece_gecmis"])
            self.assertFalse(k["aktif"])
            self.assertEqual(k["sezon"], "2025-26")

    def test_37_gecmis_kaynagi_fikstur_engeli(self):
        h = dunya_merkezi.json_oku(dunya_merkezi.LIG_HARITASI)
        k = h["kaynak_eslestirmeleri"]["eng.3"][0]
        h["kaynak_eslestirmeleri"] = {"eng.3": [k]}
        mac = dict(ornek_mac(), lig_kodu="eng.3")
        fikstur = dict(ornek_mac("SCHEDULED"), lig_kodu="eng.3")
        with patch.object(dunya_merkezi, "json_oku", return_value=h):
            with patch.object(dunya_merkezi, "kaynak_maclarini_al", return_value={"maclar": [mac, fikstur]}):
                maclar, raporlar, _ = dunya_merkezi.pilot_verileri_topla()
        self.assertEqual(len(maclar), 1)
        self.assertEqual(maclar[0]["durum"], "FINISHED")
        self.assertEqual(raporlar[0]["bankaya_aday_fikstur"], 0)

if __name__ == "__main__":
    unittest.main(verbosity=2)
