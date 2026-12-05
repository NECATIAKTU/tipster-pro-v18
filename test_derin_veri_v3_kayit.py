import unittest,datetime as dt
from derin_veri_v3_kayit import update,metrics
U=dt.timezone.utc
D=lambda d:dt.datetime(2026,12,d,tzinfo=U)
def fixture():
    rows=[dict(league='Premier League',date=f'2026-11-{i:02}',home='A',away='B',home_xg=2.,away_xg=1.,home_goals=2,away_goals=1) for i in range(20,30)]
    r={'kimlik':'eng.1|1','mac':{'lig_kodu':'eng.1','ev_sahibi':'A','deplasman':'B','tarih':D(6).isoformat(),'hesaplama_zamani_utc':D(4).isoformat()},'kilit_zamani_utc':D(4).isoformat(),'durum':'BEKLIYOR','olasiliklar':{'2.5_ust':70}}
    return rows,r
class Tests(unittest.TestCase):
    def test_lock_and_no_overwrite(self):
        rows,r=fixture(); l={}; self.assertEqual(update([r],l,rows,D(5),D(5),'a')['added'],1); old=l[r['kimlik']]['probabilities'].copy(); r['olasiliklar']['2.5_ust']=99; update([r],l,rows,D(5),D(5),'b'); self.assertEqual(l[r['kimlik']]['probabilities'],old)
    def test_no_late_lock(self):
        rows,r=fixture(); l={}; update([r],l,rows,D(6),D(6),'a'); self.assertFalse(l)
    def test_grade(self):
        rows,r=fixture(); l={}; update([r],l,rows,D(5),D(5),'a'); r.update(durum='DOGRULANDI',sonuc={'ev_gol':2,'dep_gol':1,'toplam_gol':3,'skor':'2-1'},sonuc_dogrulama_zamani_utc=D(7).isoformat()); self.assertEqual(update([r],l,rows,D(7),D(7),'b')['graded'],1); self.assertEqual(metrics(l)['2.5']['baseline']['correct'],1)
    def test_missing_data(self):
        _,r=fixture(); l={}; update([r],l,[],D(5),D(5),'a'); self.assertFalse(l)
    def test_duplicates(self):
        rows,r=fixture(); l={}; update([r,r],l,rows,D(5),D(5),'a'); self.assertFalse(l)
if __name__=='__main__': unittest.main()
