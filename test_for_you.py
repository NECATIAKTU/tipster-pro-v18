
import unittest
from datetime import datetime, timezone, date

from for_you_motoru import (
    SYSTEMS,
    periods,
    select,
    update_results,
    utc,
)


class TestForYou(unittest.TestCase):

    def setUp(self):
        self.now = datetime(
            2026, 12, 4, 22, 0,
            tzinfo=timezone.utc
        )

        self.first = date(2026, 12, 5)
        self.last = self.first

    def row(self, ident, hour, p=80, line=2.5):
        return {
            "id": ident,
            "mac": ident,
            "lig": "test",
            "tarih": (
                f"2026-12-05T{hour:02d}:00:00+00:00"
            ),
            "cizgi": line,
            "yuzde": p,
            "kaynak_kilit": self.now.isoformat()
        }

    def test_system_count(self):
        self.assertEqual(len(SYSTEMS), 11)
        self.assertEqual(len(set(SYSTEMS)), 11)

    def test_periods(self):
        output = periods(self.now)

        expected = [
            ("CUMARTESI",
             date(2026, 12, 5),
             date(2026, 12, 5)),
            ("PAZAR",
             date(2026, 12, 6),
             date(2026, 12, 6)),
            ("PAZARTESI-SALI-CARSAMBA",
             date(2026, 12, 7),
             date(2026, 12, 9)),
            ("PERSEMBE-CUMA",
             date(2026, 12, 10),
             date(2026, 12, 11))
        ]

        for item in expected:
            self.assertIn(item, output)

    def test_two_matches(self):
        rows = [
            self.row("a", 18, 85),
            self.row("b", 14, 83),
            self.row("c", 16, 76)
        ]

        matches = {
            r["id"]: {} for r in rows
        }

        result = select(
            rows, matches,
            self.first, self.last,
            self.now
        )

        self.assertEqual(len(result), 2)

    def test_duplicate_match(self):
        rows = [
            self.row("a", 14, 85),
            self.row("a", 14, 82, 3.5),
            self.row("b", 16, 80)
        ]

        result = select(
            rows, {"a": {}, "b": {}},
            self.first, self.last,
            self.now
        )

        ids = [r["id"] for r in result]

        self.assertEqual(len(ids), 2)
        self.assertEqual(len(set(ids)), 2)

    def test_chronological_order(self):
        rows = [
            self.row("a", 20, 90),
            self.row("b", 12, 85)
        ]

        result = select(
            rows, {"a": {}, "b": {}},
            self.first, self.last,
            self.now
        )

        times = [
            utc(r["tarih"]) for r in result
        ]

        self.assertEqual(times, sorted(times))

    def test_started_match_excluded(self):
        row = self.row("a", 14)

        row["tarih"] = (
            "2026-12-04T18:00:00+00:00"
        )

        result = select(
            [row], {"a": {}},
            date(2026, 12, 4),
            date(2026, 12, 4),
            self.now
        )

        self.assertEqual(result, [])

    def test_low_probability(self):
        row = self.row("a", 14, 40)

        result = select(
            [row], {"a": {}},
            self.first, self.last,
            self.now
        )

        self.assertEqual(result, [])

    def test_missing_data(self):
        row = self.row("a", 14)

        result = select(
            [row], {"a": {}},
            self.first, self.last,
            self.now
        )

        self.assertTrue(result[0]["eksik_veri"])
        self.assertEqual(result[0]["yuzde"], 80)

    def test_result_grading(self):
        now = datetime(
            2026, 12, 6, 12,
            tzinfo=timezone.utc
        )

        rows = [
            {
                **self.row("a", 14),
                "sonuc": "BEKLIYOR",
                "skor": None
            },
            {
                **self.row("b", 16),
                "sonuc": "BEKLIYOR",
                "skor": None
            }
        ]

        archive = {
            "yayinlar": [{
                "kilit": self.now.isoformat(),
                "rows": rows
            }]
        }

        records = []

        for row, home, away in (
            (rows[0], 3, 1),
            (rows[1], 1, 0)
        ):
            records.append({
                "kimlik": row["id"],
                "durum": "DOGRULANDI",
                "kilit_zamani_utc":
                    self.now.isoformat(),
                "sonuc_dogrulama_zamani_utc":
                    now.isoformat(),
                "mac": {
                    "tarih": row["tarih"],
                    "hesaplama_zamani_utc":
                        self.now.isoformat()
                },
                "sonuc": {
                    "ev_gol": home,
                    "dep_gol": away,
                    "toplam_gol": home + away
                }
            })

        update_results(
            archive, {"kayitlar": records}, now
        )

        self.assertEqual(rows[0]["sonuc"], "DOGRU")
        self.assertEqual(rows[0]["skor"], "3-1")
        self.assertEqual(rows[1]["sonuc"], "YANLIS")
        self.assertEqual(rows[1]["skor"], "1-0")

    def test_pending_without_score(self):
        row = {
            **self.row("a", 14),
            "sonuc": "BEKLIYOR",
            "skor": None
        }

        archive = {
            "yayinlar": [{
                "kilit": self.now.isoformat(),
                "rows": [row]
            }]
        }

        update_results(
            archive, {"kayitlar": []}, self.now
        )

        self.assertEqual(row["sonuc"], "BEKLIYOR")


if __name__ == "__main__":
    unittest.main()
