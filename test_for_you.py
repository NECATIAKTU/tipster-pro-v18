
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
                    "toplam_gol": home + away,
                    "skor": f"{home}-{away}"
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



class TestForYouRepair(unittest.TestCase):
    setUp = TestForYou.setUp
    row = TestForYou.row

    def test_partial_preserved_and_completed(self):
        from for_you_motoru import publish
        from collections import defaultdict
        from copy import deepcopy
        from datetime import timedelta
        pools = defaultdict(list)
        pools[SYSTEMS[0]] = [self.row("a", 14)]
        archive = {"yayinlar": []}
        matches = {"a": {}, "b": {}}
        publish(archive, pools, matches, self.now, [])
        self.assertEqual(len(archive["yayinlar"]), 1)
        old = deepcopy(archive["yayinlar"][0]["rows"][0])
        later = self.now + timedelta(hours=1)
        pools[SYSTEMS[0]].append(self.row("b", 16))
        publish(archive, pools, matches, later, [])
        rows = archive["yayinlar"][0]["rows"]
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0], old)
        self.assertEqual(rows[1]["secim_kilit"], later.isoformat())
        snapshot = deepcopy(archive)
        publish(archive, pools, matches, later, [])
        self.assertEqual(archive, snapshot)

    def test_null_math_and_date_validation(self):
        from for_you_motoru import collect, write
        from tempfile import TemporaryDirectory
        from pathlib import Path
        m = {"id":"test|a", "tarih":"2026-12-05T14:00:00Z", "lig_kodu":"test", "lig":"test", "ev_sahibi":"a", "deplasman":"b", "hesaplama_zamani_utc":self.now.isoformat(), "kilit_zamani_utc":self.now.isoformat(), "olasiliklar":{"1.5_ust":85, "2.5_ust":70}, "kilitli_secim":"1.5 UST"}
        record = {"id":m["id"], "tarih":m["tarih"], "kilit_zamani":self.now.isoformat(), "motorlar":{"PUSULA X":None,"ATLAS X":{"1.5":85}}}
        with TemporaryDirectory() as folder:
            p=Path(folder)
            write(p/"panel_tahminler.json", {"tahminler":[m]})
            write(p/"v18_dogrulanan_sonuclar.json", {"kayitlar":[]})
            write(p/"aslan_dogrulanan_sonuclar.json", {"kayitlar":[{"id":m["id"],"tarih":"2026-12-05T15:00:00Z","gol_cizgisi":2.5,"model_yuzdesi":80,"kilit_zamani_utc":self.now.isoformat()}]})
            write(p/"top_elit_panel.json", {"yayinlar":[]})
            write(p/"ozel_tahmin_arsivi_v2.json", {"kayitlar":[]})
            pools, _, _, health = collect(p, self.now, {"maclar":[None,{**record,"motorlar":None},record]})
            self.assertEqual(len(pools["ATLAS X"]),1)
            self.assertEqual(pools["ASLAN MODU"],[])
            self.assertEqual(len(pools["FIRSAT TAHMIN"]),1)
            self.assertFalse(any("MERSIN veri kaynagi" in x for x in health))

    def test_future_source_lock_rejected(self):
        from datetime import timedelta
        row=self.row("a",14)
        row["kaynak_kilit"]=(self.now+timedelta(hours=1)).isoformat()
        self.assertEqual(select([row],{"a":{}},self.first,self.last,self.now),[])


if __name__ == "__main__":
    unittest.main()
