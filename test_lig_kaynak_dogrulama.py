import unittest
from datetime import datetime, timedelta, timezone
from lig_kaynak_dogrulama import (
    mac_gecerli,
    skor_gecerli,
    lig_dogrula
)

NOW = datetime(2026, 11, 29, tzinfo=timezone.utc)


def ornek_mac(kimlik, tamamlandi):
    tarih = NOW + timedelta(
        days=-1 if tamamlandi else 1
    )

    return {
        "id": kimlik,
        "date": tarih.isoformat(),
        "status": {
            "type": {
                "completed": tamamlandi,
                "state": "post" if tamamlandi else "pre"
            }
        },
        "competitions": [{
            "competitors": [
                {
                    "homeAway": "home",
                    "team": {"displayName": "Home City"},
                    "score": "3"
                },
                {
                    "homeAway": "away",
                    "team": {"displayName": "Away United"},
                    "score": "2"
                }
            ]
        }]
    }


class KaynakTestleri(unittest.TestCase):

    def test_mac_kimligi(self):
        self.assertTrue(mac_gecerli(ornek_mac("1", True)))
        self.assertFalse(mac_gecerli({}))

    def test_skor(self):
        self.assertTrue(skor_gecerli(ornek_mac("1", True)))
        self.assertFalse(skor_gecerli(ornek_mac("2", False)))

    def test_negatif_skor(self):
        mac = ornek_mac("1", True)
        mac["competitions"][0]["competitors"][0]["score"] = "-1"
        self.assertFalse(skor_gecerli(mac))

    def test_kaynak_erisim(self):
        def fetch(kod, baslangic, bitis):
            return {
                "leagues": [
                    {"slug": kod, "name": "Test League"}
                ],
                "events": [
                    ornek_mac("1", True),
                    ornek_mac("1", True),
                    ornek_mac("2", False)
                ]
            }

        sonuc = lig_dogrula(
            "test.1", "Test League", NOW, fetch
        )

        self.assertEqual(
            sonuc["durum"], "KAYNAK_ERISIMI_VAR"
        )
        self.assertEqual(sonuc["gecmis_mac"], 1)
        self.assertEqual(sonuc["gelecek_mac"], 1)
        self.assertFalse(sonuc["aktif_edildi"])

    def test_yanlis_lig(self):
        def fetch(*args):
            return {
                "leagues": [
                    {"slug": "wrong.1", "name": "Wrong"}
                ],
                "events": []
            }

        sonuc = lig_dogrula(
            "test.1", "Test League", NOW, fetch
        )

        self.assertEqual(
            sonuc["durum"], "LIG_KIMLIGI_DOGRULANMADI"
        )

    def test_bos_kaynak(self):
        def fetch(*args):
            return {
                "leagues": [
                    {"slug": "test.1", "name": "Test League"}
                ],
                "events": []
            }

        sonuc = lig_dogrula(
            "test.1", "Test League", NOW, fetch
        )

        self.assertEqual(
            sonuc["durum"], "VERI_BULUNAMADI"
        )

    def test_baglanti_hatasi(self):
        def fetch(*args):
            raise OSError("Baglanti hatasi")

        sonuc = lig_dogrula(
            "test.1", "Test League", NOW, fetch
        )

        self.assertEqual(
            sonuc["durum"], "KAYNAK_HATASI"
        )
        self.assertFalse(sonuc["aktif_edildi"])


if __name__ == "__main__":
    unittest.main()
