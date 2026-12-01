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
            sonuc["toplam_lig"], 51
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
if __name__ == "__main__":
    unittest.main(verbosity=2)
