import unittest, datetime as d
import derin_veri_v3 as v
class Tests(unittest.TestCase):
    def test_tail(self):
        self.assertAlmostEqual(v.tail(0,2.5),0); self.assertGreater(v.tail(3,1.5),v.tail(3,2.5))
    def test_cutoff(self):
        idx={('eng.1','a'):[(d.date(2026,1,1),'home',2,1,3),(d.date(2026,1,2),'away',99,99,99)]}
        self.assertEqual(v.profile(idx,'eng.1','A',d.date(2026,1,2))['last5']['xg'],2)
    def test_missing(self):
        self.assertIsNone(v.profile({},'eng.1','A',d.date.today())['last10'])
    def test_venue(self):
        idx={('eng.1','a'):[(d.date(2026,1,1),'home',2,1,3),(d.date(2026,1,2),'away',4,2,1)]}
        self.assertEqual(v.profile(idx,'eng.1','A',d.date(2026,1,3),'away')['last10']['xg'],4)
    def test_league_isolation(self):
        self.assertIsNone(v.profile({('eng.2','a'):[(d.date(2026,1,1),'home',2,1,3)]},'eng.1','A',d.date.today())['last10'])
if __name__=='__main__': unittest.main()
