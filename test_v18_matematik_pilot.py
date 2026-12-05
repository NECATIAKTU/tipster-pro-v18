import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch
from v18_matematik_pilot import candidate, calibration_replay, metrics
from gercek_tahmin_v18 import historical_stats
from top_elit_motoru import calibration, grade, create, list_audit, shadow_grade

NOW=datetime(2026,12,3,4,tzinfo=timezone.utc)
class PilotTests(unittest.TestCase):
    def test_candidate_monotonic(self):
        rows=[(NOW-timedelta(days=30-i),'A','B',i%4,i%3) for i in range(25)]
        p=candidate(rows,'A','B')
        self.assertEqual(len(p),6)
        self.assertTrue(all(0<=v<=1 for v in p))
        self.assertEqual(p,sorted(p,reverse=True))
    def test_candidate_small_sample(self):
        with self.assertRaises(ValueError): candidate([], 'A','B')
    def test_metrics(self):
        self.assertEqual(metrics([(1,1),(0,0)])['brier'],0)
    def test_calibration_no_future(self):
        self.assertEqual(calibration_replay([])['test_mac'],0)
    def test_future_date_rejected(self):
        e={'id':'x','date':(NOW+timedelta(days=1)).isoformat(),'status':{'type':{'completed':True}}}
        with patch('gercek_tahmin_v18.banka_verisini_oku',return_value=[]):
            _,audit=historical_stats('eng.1',NOW,5,lambda *_:{'events':[e]})
        self.assertEqual(audit['tarih_reddedilen'],5)
        self.assertEqual(audit['tamamlanmis_mac'],0)
    def test_grade_requires_valid_lock(self):
        r = {
            'kimlik': 'x',
            'durum': 'DOGRULANDI',
            'mac': {
                'id': 'x',
                'lig': 'eng.1',
                'ev_sahibi': 'A',
                'deplasman': 'B',
                'tarih': NOW.isoformat(),
                'hesaplama_zamani_utc': (NOW-timedelta(days=1)).isoformat(),
                'tahmin': {'2.5_ust': 70}
            },
            'kilit_zamani_utc': (NOW+timedelta(hours=1)).isoformat(),
            'sonuc_dogrulama_zamani_utc': (NOW+timedelta(hours=3)).isoformat(),
            'sonuc': {'toplam_gol': 3, 'ev_gol': 2, 'dep_gol': 1, 'skor': '2-1'}
        }
        row = {
            'id': 'x',
            'lig': 'eng.1',
            'mac': 'A - B',
            'tarih': NOW.isoformat(),
            'hesaplama_zamani_utc': (NOW-timedelta(days=1)).isoformat(),
            'cizgi': 2.5
        }
        self.assertEqual(grade([row],{'x':r})[0]['sonuc'],'BEKLIYOR')
        r['kilit_zamani_utc']=(NOW-timedelta(hours=1)).isoformat()
        self.assertEqual(grade([row],{'x':r})[0]['sonuc'],'DOGRU')
        self.assertEqual(calibration([r,r],NOW+timedelta(days=1))[(2.5,7)][0],1)
    def test_shadow_separate_and_high_first(self):
        def match(id,p):
            return {'id':id,'tarih':(NOW+timedelta(hours=1)).isoformat(),'hesaplama_zamani_utc':(NOW-timedelta(hours=2)).isoformat(),'kilit_zamani_utc':(NOW-timedelta(hours=1)).isoformat(),'ev_sahibi':'A','deplasman':'B','olasiliklar':p}
        panel=[match(str(i),{'1.5_ust':90,'2.5_ust':40}) for i in range(5)] + [match('high',{'1.5_ust':80,'2.5_ust':70})]
        pub=create(panel,[],NOW)
        self.assertEqual(list_audit(pub['listeler'])['top5']['ust_2_5_ve_uzeri'],0)
        self.assertEqual(list_audit(pub['deney_listeleri'])['top5']['ust_2_5_ve_uzeri'],1)
        self.assertNotIn('deney_kilit_utc',pub['listeler']['top5'][0])
        self.assertEqual(len(shadow_grade(pub['deney_listeleri']['top5'],{})),5)
        self.assertEqual(shadow_grade([{'id':'x','tarih':NOW.isoformat(),'deney_kilit_utc':NOW.isoformat(),'cizgi':2.5}],{}),[])
if __name__=='__main__': unittest.main()

class FormAuditTests(unittest.TestCase):
    def test_malformed_form(self):
        from top_elit_motoru import form
        from yuksek_gol_radari_v1 import gol_dagilimi
        for raw in (None, 5, 'bad', {'ev':7,'dep':True}):
            detail, signals, warnings = form({'gol_gecmisi':raw},2.5)
            self.assertEqual(detail,{})
            self.assertEqual(signals,[])
            self.assertTrue(warnings)
            self.assertIsNone(gol_dagilimi(raw))
    def test_form_counts_and_features(self):
        from top_elit_motoru import form
        from yuksek_gol_radari_v1 import gol_dagilimi
        seq=[[0,0],[1,1],[2,1],[3,0],[1,0],[True,1],[-1,2],[3]]
        f,_,w=form({'gol_gecmisi':{'ev':seq,'dep':seq}},2.5)
        self.assertEqual(f['ev']['5']['n'],5)
        self.assertEqual(f['ev']['5']['iki_takim_gol'],40)
        self.assertEqual(f['ev']['5']['golsuz_mac'],20)
        self.assertTrue(any('geçersiz' in x for x in w))
        self.assertEqual(gol_dagilimi({'ev':seq,'dep':seq})['ev']['mac_sayisi'],5)
    def test_chronological_offsets(self):
        def event(i,date,score):
            return {'id':i,'date':date,'status':{'type':{'completed':True}},'competitions':[{'competitors':[{'homeAway':'home','team':{'displayName':'A'},'score':str(score)},{'homeAway':'away','team':{'displayName':'B'},'score':'0'}]}]}
        events=[event('a','2026-12-01T23:00:00-02:00',2),event('b','2026-12-02T00:00:00+00:00',1)]
        with patch('gercek_tahmin_v18.banka_verisini_oku',return_value=[]):
            stats,_=historical_stats('eng.1',NOW,5,lambda *_:{'events':events})
        self.assertEqual(stats['A']['son_maclar'],[(1,0),(2,0)])

class CalibrationAuditTests(unittest.TestCase):
    def record(self,i):
        t=NOW+timedelta(days=i*2)
        return {'kimlik':str(i),'durum':'DOGRULANDI','mac':{'id':str(i),'tarih':t.isoformat(),'hesaplama_zamani_utc':(t-timedelta(hours=3)).isoformat(),'tahmin':{f'{k+.5:.1f}_ust':p for k,p in enumerate([80,60,40,20,10,5],1)}},'kilit_zamani_utc':(t-timedelta(hours=2)).isoformat(),'sonuc_dogrulama_zamani_utc':(t+timedelta(hours=3)).isoformat(),'sonuc':{'ev_gol':2,'dep_gol':1,'toplam_gol':3}}
    def test_temporal_and_duplicate(self):
        from v18_matematik_pilot import calibration_audit
        rows=[self.record(i) for i in range(55)]
        a=calibration_audit(rows+[rows[0]])
        self.assertEqual(a['gecerli_mac'],55);self.assertEqual(a['test_mac'],5);self.assertFalse(a['aktif'])
    def test_conflicting_and_bad_score(self):
        from v18_matematik_pilot import calibration_audit
        import copy
        r=self.record(1);q=copy.deepcopy(r);q['sonuc'].update(ev_gol=0,toplam_gol=1)
        b=self.record(2);b['sonuc']['toplam_gol']=4
        a=calibration_audit([r,q,b]);self.assertEqual(a['celiskili_kimlik'],1);self.assertEqual(a['gecerli_mac'],0)
    def test_future_outcomes_excluded(self):
        from v18_matematik_pilot import calibration_audit
        rows=[self.record(i) for i in range(55)]
        for r in rows:r['sonuc_dogrulama_zamani_utc']=(NOW+timedelta(days=200)).isoformat()
        self.assertEqual(calibration_audit(rows)['test_mac'],0)
