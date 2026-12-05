import unittest, tempfile
from pathlib import Path
from derin_veri_v1 import *
class Pilot(unittest.TestCase):
    def fixture(self):
        return {'header':{'id':'7','competitions':[{'status':{'type':{'completed':True,'name':'STATUS_FULL_TIME'}},'competitors':[{'team':{'id':'1'},'homeAway':'home'},{'team':{'id':'2'},'homeAway':'away'}]}]},'boxscore':{'teams':[{'team':{'id':'2'},'statistics':[{'name':'expectedGoals','displayValue':'1.2'},{'name':'shotsOnTarget','displayValue':'4'}]},{'team':{'id':'1'},'statistics':[{'name':'expectedGoals','displayValue':'2.1'},{'name':'saves','displayValue':'3'}]}]}}
    def test_identity_order(self):
        x=parse_summary(self.fixture(),'7');self.assertEqual(x['home']['xg'],2.1);self.assertEqual(x['home']['xga'],1.2);self.assertEqual(x['home']['save_rate_proxy'],.75)
    def test_missing(self): self.assertIsNone(parse_summary(self.fixture(),'7')['away']['saves'])
    def test_event(self):
        with self.assertRaises(ValueError):parse_summary(self.fixture(),'8')
    def test_extra_time(self):
        x=self.fixture();x['header']['competitions'][0]['status']['type']['name']='STATUS_FINAL_AET'
        with self.assertRaises(ValueError):parse_summary(x,'7')
    def test_invalid(self):
        for v in ['nan','inf',-1,True,None]:self.assertIsNone(number(v))
    def test_no_overwrite(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'test.json';write_new(p,{} )
            with self.assertRaises(FileExistsError):write_new(p,{'new':1})
    def test_cutoff(self):
        now=date('2026-12-05T12:00:00Z');m={'tarih':'2026-12-06T12:00:00Z','lig_kodu':'eng.1','ev_sahibi':'A','deplasman':'B'};r={'mac':{'tarih':'2026-12-04T12:00:00Z','lig_kodu':'eng.1','ev_sahibi':'A','deplasman':'C'},'sonuc_dogrulama_zamani_utc':'2026-12-06T00:00:00Z','sonuc':{'ev_gol':1,'dep_gol':0}}
        self.assertEqual(history_features([r],m,now)['home']['sample'],0)
if __name__=='__main__':unittest.main()
