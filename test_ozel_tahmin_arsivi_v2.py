import unittest
from datetime import datetime, timezone
from copy import deepcopy

from ozel_tahmin_arsivi_v2 import produce


NOW = datetime(
    2026, 11, 28, 6, 30,
    tzinfo=timezone.utc
)


def mac(
    kimlik="test-1",
    secim="1.5 UST",
    tarih="2026-11-28T15:00:00+00:00"
):
    return {
        "id": kimlik,
        "lig": "Test Ligi",
        "lig_kodu": "eng.1",
        "ev_sahibi": "Takim A",
        "deplasman": "Takim B",
        "tarih": tarih,
        "hesaplama_zamani_utc":
            "2026-11-28T05:00:00+00:00",
        "kilit_zamani_utc":
            "2026-11-28T06:00:00+00:00",
        "kilitli_secim": secim,
        "olasiliklar": {
            "1.5_ust": 85,
            "2.5_ust": 72,
            "3.5_ust": 65,
            "4.5_ust": 40,
            "5.5_ust": 20,
            "6.5_ust": 10
        }
    }


class TestOzelTahminArsivi(unittest.TestCase):

    def setUp(self):
        self.archive = {
            "version": 2,
            "kayitlar": []
        }

    def run_panel(self, rows):
        return produce(
            {"tahminler": rows},
            self.archive,
            NOW
        )

    def test_duplicate_does_not_consume_limit(self):
        rows = [mac()] * 25 + [mac(kimlik="other")]
        result, added = self.run_panel(rows)
        self.assertEqual(added, 6)

    def test_conflicting_identity_excluded(self):
        row = mac()
        other = mac(tarih="2026-11-28T16:00:00+00:00")
        self.assertEqual(self.run_panel([row, other])[1], 0)

    def test_bad_date_and_missing_team(self):
        row = mac(); row["tarih"] = 123
        other = mac(); del other["ev_sahibi"]
        self.assertEqual(self.run_panel([row, other])[1], 0)

    def test_uc_bolum(self):
        result, added = self.run_panel(
            [mac()]
        )

        self.assertEqual(added, 3)

        sections = {
            r["bolum"]
            for r in result["kayitlar"]
        }

        self.assertEqual(
            sections,
            {"star", "opp", "discover"}
        )

    def test_tekrar_kayit_yok(self):
        first, _ = self.run_panel([mac()])

        second, added = produce(
            {"tahminler": [mac()]},
            first,
            NOW
        )

        self.assertEqual(added, 0)

        self.assertEqual(
            first["kayitlar"],
            second["kayitlar"]
        )

    def test_baslamis_mac(self):
        row = mac(
            tarih="2026-11-28T05:30:00+00:00"
        )

        result, added = self.run_panel([row])

        self.assertEqual(added, 0)
        self.assertEqual(result["kayitlar"], [])

    def test_kilit_zamani(self):
        row = mac()

        row["kilit_zamani_utc"] = (
            "2026-11-28T07:00:00+00:00"
        )

        _, added = self.run_panel([row])

        self.assertEqual(added, 0)

    def test_eski_kayit_korunur(self):
        first, _ = self.run_panel([mac()])

        original = deepcopy(
            first["kayitlar"]
        )

        row = mac()

        row["olasiliklar"]["1.5_ust"] = 95

        second, _ = produce(
            {"tahminler": [row]},
            first,
            NOW
        )

        self.assertEqual(
            second["kayitlar"],
            original
        )

    def test_firsat_cizgisi(self):
        result, _ = self.run_panel([mac()])

        rows = [
            r for r in result["kayitlar"]
            if r["bolum"] == "opp"
        ]

        self.assertEqual(rows[0]["cizgi"], "2.5")

    def test_kesif_cizgisi(self):
        result, _ = self.run_panel([mac()])

        rows = [
            r for r in result["kayitlar"]
            if r["bolum"] == "discover"
        ]

        self.assertEqual(rows[0]["cizgi"], "3.5")

    def test_gecersiz_yuzde(self):
        row = mac()

        row["olasiliklar"]["3.5_ust"] = 150

        result, _ = self.run_panel([row])

        self.assertFalse(
            any(
                r["bolum"] == "discover"
                for r in result["kayitlar"]
            )
        )

    def test_uefa_haric(self):
        row = mac()
        row["lig_kodu"] = "uefa.champions"

        _, added = self.run_panel([row])

        self.assertEqual(added, 0)

    def test_liste_limitleri(self):
        rows = [
            mac(kimlik=f"test-{i}")
            for i in range(40)
        ]

        result, added = self.run_panel(rows)

        self.assertEqual(added, 70)

        for section, expected in [
            ("star", 20),
            ("opp", 20),
            ("discover", 30)
        ]:
            count = sum(
                r["bolum"] == section
                for r in result["kayitlar"]
            )

            self.assertEqual(count, expected)


if __name__ == "__main__":
    unittest.main()
