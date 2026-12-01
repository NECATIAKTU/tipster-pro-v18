import json
import os
import tempfile
import unittest
from datetime import datetime,timedelta,timezone
from pathlib import Path
from unittest.mock import patch
import dvm_entegrasyon as d
import gercek_tahmin_v18 as model
import v18_sonuc_takip as takip

NOW=datetime(2026,12,1,12,tzinfo=timezone.utc)

def raw(i,days,finished=True):
    return {'leagueShortcut':'bl3','leagueSeason':2026,'matchID':i,'matchDateTimeUTC':(NOW+timedelta(days=days)).isoformat(),'team1':{'teamName':'Home City'},'team2':{'teamName':'Away United'},'matchIsFinished':finished,'matchResults':[{'resultTypeID':2,'pointsTeam1':2,'pointsTeam2':1}] if finished else []}

class BridgeTests(unittest.TestCase):
    def test_parse_and_conflict(self):
        a=raw(1,-1);b=raw(1,-1);b['matchResults'][0]['pointsTeam1']=3
        self.assertEqual(d.snapshot(NOW,lambda _: [a,b]),[])
        self.assertEqual(d.snapshot(NOW,lambda _: [a,a]),[d.parse(a)])
        self.assertEqual(d.snapshot(NOW,lambda _: [a,raw(2,-1)]),[])
        a['matchResults'][0]['pointsTeam1']=True
        self.assertIsNone(d.parse(a))
    def test_pipeline(self):
        with tempfile.TemporaryDirectory() as td:
            f=Path(td)/'fixture.json';s=Path(td)/'snapshot.json'
            original={'olusturulma_utc':NOW.isoformat(),'aralik_bitis_utc':(NOW+timedelta(days=7)).isoformat(),'maclar':[]}
            d.atomic(f,original)
            rows=[raw(i,-i) for i in range(1,13)]+[raw(99,2,False),raw(100,8,False)]
            with patch.dict('fikstur_yeni.LIGLER',{},clear=True):
                self.assertEqual(d.prepare(f,s,NOW,lambda _:rows,lambda: {'gecmis':{},'fikstur':{},'karantina':{}}),1)
                with patch.dict(os.environ,{'DVM_SNAPSHOT':str(s)}):
                    result=model.produce(json.loads(f.read_text()),NOW,30,lambda *_: self.fail('ESPN queried for DVM league'))
            self.assertEqual(len(result['tahminler']),1)
            m=result['tahminler'][0];self.assertEqual(m['id'],d.PREFIX+'99');self.assertEqual(m['dvm_eklenen'],12)
            self.assertEqual(m['veri_kaynagi'],'OpenLigaDB / DVM')
            rec={'kimlik':m['id'],'mac':m,'durum':'BEKLIYOR'}
            self.assertEqual(takip.espn_sonuclari([rec],lambda *_: self.fail('ESPN result query'),NOW+timedelta(days=3)),{})
            score=d.results([rec],NOW+timedelta(days=3),lambda _:raw(99,2))
            self.assertEqual(score[m['id']]['skor'],'2-1')
            self.assertEqual(d.results([rec],NOW+timedelta(days=3),lambda _:raw(99,1)),{})
            self.assertEqual(d.results([rec],NOW+timedelta(days=3),lambda _:raw(100,2)),{})
    def test_espn_ownership_and_failure(self):
        with tempfile.TemporaryDirectory() as td:
            f=Path(td)/'fixture.json';s=Path(td)/'snapshot.json'
            d.atomic(f,{'aralik_bitis_utc':(NOW+timedelta(days=7)).isoformat(),'maclar':[]});old=f.read_bytes()
            with patch.dict('fikstur_yeni.LIGLER',{d.LIG:d.AD}):
                self.assertEqual(d.prepare(f,s,NOW,lambda _:self.fail('DVM request')),0)
            self.assertEqual(old,f.read_bytes())
            with patch.dict('fikstur_yeni.LIGLER',{},clear=True):
                with self.assertRaises(OSError): d.prepare(f,s,NOW,lambda _: (_ for _ in ()).throw(OSError('offline')))
            self.assertEqual(old,f.read_bytes());self.assertFalse(s.exists())
    def test_bank_conflict_and_quarantine(self):
        r=d.parse(raw(1,-1));old=dict(r,kaynak_id='1');old['ev_gol']=9
        bank={'gecmis':{'k':old},'fikstur':{},'karantina':{}}
        self.assertEqual(d.bank_check([r],bank)[0],[])
        old['ev_gol']=2
        self.assertEqual(d.bank_check([r],bank)[1]['banka_eslesen'],1)
        bank['karantina']['k']=[{}]
        self.assertEqual(d.bank_check([r],bank)[0],[])
    def test_result_failure(self):
        r=d.parse(raw(99,-2));rec={'kimlik':r['id'],'mac':r,'durum':'BEKLIYOR'}
        self.assertEqual(d.results([rec],NOW,lambda _: (_ for _ in ()).throw(OSError('offline'))),{})
    def test_stale_snapshot(self):
        with tempfile.TemporaryDirectory() as td:
            s=Path(td)/'snapshot.json';d.atomic(s,{'created':(NOW-timedelta(hours=3)).isoformat(),'history':[]})
            with patch.dict(os.environ,{'DVM_SNAPSHOT':str(s)}):
                with self.assertRaises(ValueError): d.history(NOW,30)

if __name__=='__main__': unittest.main()
