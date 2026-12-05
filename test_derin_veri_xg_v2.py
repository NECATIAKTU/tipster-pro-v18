import unittest, datetime as dt
from derin_veri_xg_v2 import parse,profiles,number
HEADER='match_id,match_date,league,home_team,away_team,home_score,away_score,xg_home,xg_away\n'
class TestXG(unittest.TestCase):
    def test_missing_and_future(self):
        rows,rej=parse(HEADER+'1,2026-01-01,L,A,B,2,0,1.5,0.3\n2,2026-01-02,L,A,C,0,0,,0\n3,2026-01-03,L,A,C,0,0,0,0\n',dt.date(2026,1,3))
        self.assertEqual(len(rows),1); self.assertEqual(rej['missing_xg'],1); self.assertEqual(rej['cutoff_or_future'],1)
        a=profiles(rows)[0]; self.assertEqual(a['last5']['xga'],0.3); self.assertIsNone(a['away10'])
    def test_zero_and_invalid(self):
        self.assertEqual(number('0'),0); self.assertIsNone(number('nan')); self.assertIsNone(number('-1'))
    def test_conflict(self):
        rows,rej=parse(HEADER+'1,2026-01-01,L,A,B,2,0,1,0\n1,2026-01-01,L,A,B,2,0,2,0\n',dt.date(2026,1,3)); self.assertFalse(rows); self.assertEqual(rej['conflicting_matches'],1)
    def test_schema(self):
        with self.assertRaises(ValueError): parse('wrong\n1',dt.date.today())
if __name__=='__main__': unittest.main()
