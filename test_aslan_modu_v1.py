import copy
import unittest

from aslan_modu_v1 import build, inspect


class TestAslanModu(unittest.TestCase):

    def test_yuksek_gol_kesfi(self):
        mac = {
            "tahmin": {
                "1.5_ust": 90,
                "2.5_ust": 80,
                "3.5_ust": 70,
                "4.5_ust": 55,
                "5.5_ust": 30,
                "6.5_ust": 10,
            }
        }
        sonuc = inspect(mac)
        self.assertEqual(sonuc["durum"], "KESIF_ADAYI")
        self.assertEqual(
            sonuc["en_yuksek_uygun_cizgi"]["cizgi"],
            "4.5 UST"
        )

    def test_esik_alti_analiz_durmaz(self):
        mac = {"tahmin": {
            "1.5_ust": 49,
            "2.5_ust": 35
        }}
        sonuc = inspect(mac)
        self.assertEqual(sonuc["durum"], "INCELEME")
        self.assertEqual(
            sonuc["en_yuksek_uygun_cizgi"]["cizgi"],
            "1.5 UST"
        )

    def test_eksik_veri(self):
        sonuc = inspect({"tahmin": {}})
        self.assertEqual(sonuc["durum"], "VERI_YOK")

    def test_v18_verisi_korunur(self):
        veri = {
            "model": "TIPSTER PRO V18",
            "tahminler": [{
                "id": "123",
                "lig_kodu": "tur.1",
                "ev_sahibi": "A",
                "deplasman": "B",
                "tahmin": {"2.5_ust": 75}
            }]
        }
        orijinal = copy.deepcopy(veri)
        rapor = build(veri)
        self.assertEqual(veri, orijinal)
        self.assertEqual(rapor["mac_sayisi"], 1)


if __name__ == "__main__":
    unittest.main()

class TestAslanSonucGuvenligi(unittest.TestCase):
    def test_tarih_celiskisi_arsivi_degistirmez(self):
        import aslan_sonuc_takip as a
        from unittest.mock import patch
        from datetime import datetime, timezone
        t='2026-11-28T23:00:00+00:00'
        row={'id':'arg.1|123','tarih':t,'rapor_zamani_utc':'2026-11-26T12:00:00+00:00','kilit_zamani_utc':'2026-11-26T13:00:00+00:00','gol_cizgisi':'2.5','durum':'BEKLIYOR'}
        old=copy.deepcopy(row)
        with patch.object(a,'oku',return_value=[row]), patch.object(a,'v18_skor_haritasi',return_value={row['id']:{'tarih':datetime(2026,11,29,tzinfo=timezone.utc),'skor':'3-0','toplam_gol':3}}), patch.object(a,'simdi',return_value=datetime(2026,12,3,tzinfo=timezone.utc)), patch.object(a,'yaz'):
            report=a.kontrol()
        self.assertEqual(row,old)
        self.assertEqual(report['inceleme'],1)
        self.assertEqual(report['degerlendirilen'],0)
        self.assertEqual(report['kayitlar'][0]['durum'],'INCELEME')

    def test_ters_kilit_zamani(self):
        import aslan_sonuc_takip as a
        from unittest.mock import patch
        from datetime import datetime, timezone
        row={'id':'x','tarih':'2026-11-28T23:00:00+00:00','rapor_zamani_utc':'2026-11-26T14:00:00+00:00','kilit_zamani_utc':'2026-11-26T13:00:00+00:00','gol_cizgisi':'2.5'}
        with patch.object(a,'oku',return_value=[row]),patch.object(a,'v18_skor_haritasi',return_value={}),patch.object(a,'simdi',return_value=datetime(2026,12,3,tzinfo=timezone.utc)),patch.object(a,'yaz'):
            report=a.kontrol()
        self.assertEqual(report['inceleme'],1)
