import unittest
import datetime as dt
import dvm_world_expansion_v1 as m

class Tests(unittest.TestCase):
    def test_dates(self):
        self.assertIsNone(m.kickoff('2026-12-14T12:00:00'))
        self.assertIsNotNone(m.kickoff('2026-12-14T12:00:00Z'))
    def test_conflict(self):
        now=dt.datetime(2026,12,13,tzinfo=m.UTC)
        day=now.date()-dt.timedelta(days=2)
        self.assertEqual(m.summarize([m.row(day,'A','B',1,2),m.row(day,'A','B',2,1)],now)['gecmis365'],0)
    def test_no_fabricated_kickoff(self):
        now=dt.datetime(2026,12,13,tzinfo=m.UTC)
        rows=list(m.parse_of({'matches':[{'date':'2026-12-14','team1':'A','team2':'B','time':'12:00'}]}))
        result=m.summarize(rows,now)
        self.assertEqual(result['fikstur'],0); self.assertEqual(result['saat_bekleyen'],1)
    def test_identity(self):
        with self.assertRaises(ValueError): list(m.parse_espn({'leagues':[{'slug':'eng.1'}]},'eng.2'))
    def test_link_scope(self):
        links=m.of_links('<a href="x_2026_cz1.json">a</a><a href="https://other.net/x_2026_cz1.json">b</a>','https://openfootball.github.io/europe/',2026)
        self.assertEqual(len(links),1)
    def test_windows(self):
        now=dt.datetime(2026,12,13,tzinfo=m.UTC)
        rows=[m.row(now.date()-dt.timedelta(days=n),'A','B',1,0) for n in (1,150,151,365,366)]
        s=m.summarize(rows,now); self.assertEqual((s['gecmis150'],s['gecmis365']),(2,4))
