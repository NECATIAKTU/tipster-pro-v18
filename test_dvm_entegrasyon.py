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

class SharedBridgeTests(unittest.TestCase):
    def row(self, day, home='Home City', away='Away United', score=(2,1), league='eng.1'):
        return dict(lig_kodu=league, sezon='2026-27', kaynak='OpenFootball', durum='FINISHED', tarih=day.isoformat(), ev_sahibi=home, deplasman=away, ev_gol=score[0], dep_gol=score[1])
    def event(self, day, home='Home City', away='Away United'):
        return {'date':day.isoformat(), 'competitions':[{'competitors':[{'homeAway':'home','team':{'displayName':home},'score':'2'},{'homeAway':'away','team':{'displayName':away},'score':'1'}]}]}
    def test_scope(self):
        self.assertEqual(len(d.DVM_LIGLER),18)
        self.assertFalse(d.DVM_LIGLER & d.ADAY_LIGLER)
        self.assertFalse(d.DVM_LIGLER & {'rus.1'})
    def test_reconcile(self):
        day=NOW.date()-timedelta(days=2)
        events={'espn':self.event(day)}
        rows=[self.row(day),self.row(day-timedelta(days=14)),self.row(day-timedelta(days=14)),self.row(day-timedelta(days=28),home='Unknown')]
        audit=d.reconcile_history(events,rows,'eng.1',NOW,90)
        self.assertEqual((audit['dvm_eslesen'],audit['dvm_eklenen'],audit['dvm_belirsiz']),(1,1,1))
        self.assertEqual(len(events),2)
    def test_conflict_and_window(self):
        day=NOW.date()-timedelta(days=2)
        events={'espn':self.event(day)}
        rows=[self.row(day,score=(4,1)),self.row(day-timedelta(days=14)),self.row(day-timedelta(days=14),score=(3,1)),self.row(day-timedelta(days=100)),self.row(NOW.date())]
        audit=d.reconcile_history(events,rows,'eng.1',NOW,90)
        self.assertEqual(audit['dvm_celiski'],2)
        self.assertEqual(len(events),1)
    def test_all_sources_independent(self):
        calls=[]
        def getter(url):
            calls.append(url)
            raise OSError('offline')
        with tempfile.TemporaryDirectory() as td:
            out=Path(td)/'shared.json'
            result=d.prepare_shared(out,NOW,lambda:{'gecmis':{},'fikstur':{},'karantina':{}},getter)
            self.assertEqual(set(result),d.DVM_LIGLER)
            self.assertEqual(len(calls),15)
            self.assertTrue(all('KAYNAK_HATASI' in result[k] or result[k] == 'KAYNAK_ESLESTIRMESI_BEKLIYOR' for k in d.DVM_LIGLER-{d.LIG}))
            self.assertTrue(out.exists())
    def test_real_source_mixed_score_shapes(self):
        day=NOW.date()-timedelta(days=2)
        def getter(url):
            if '/en.1.json' not in url: raise OSError('offline')
            return {'matches':[
                {'date':day.isoformat(),'team1':'Home City','team2':'Away United','score':{'ft':[2,1]}},
                {'date':(day-timedelta(days=14)).isoformat(),'team1':'Home City','team2':'Away United','score':[0,0]},
                {'date':(day-timedelta(days=28)).isoformat(),'team1':'Home City','team2':'Away United','score':{'ft':[3,1]}},
                {'date':day.isoformat(),'team1':'A','team2':'B','score':[True,0]},
                {'date':day.isoformat(),'team1':'A','team2':'B','score':{'ht':[1,0]}},
                {'date':NOW.date().isoformat(),'team1':'A','team2':'B','score':{'ft':[1,0]}},
                None]}
        with tempfile.TemporaryDirectory() as td:
            out=Path(td)/'shared.json'
            result=d.prepare_shared(out,NOW,lambda:{'gecmis':{},'fikstur':{},'karantina':{}},getter)
            self.assertEqual(result['eng.1'],'GUNCEL_GECMIS_VAR')
            rows=json.loads(out.read_text())['history']['eng.1']
            self.assertEqual(len(rows),3)
            self.assertTrue(rows[1]['yalnizca_dogrulama'])
            events={'espn':self.event(day)}
            audit=d.reconcile_history(events,rows,'eng.1',NOW,90)
            self.assertEqual((audit['dvm_eslesen'],audit['dvm_eklenen'],audit['dvm_belirsiz']),(1,1,1))
    def test_404_preserves_bank_and_espn(self):
        from urllib.error import HTTPError
        day=NOW.date()-timedelta(days=2)
        def getter(url): raise HTTPError(url,404,'Not Found',None,None)
        bank={'gecmis':{'x':self.row(day)},'fikstur':{},'karantina':{}}
        with tempfile.TemporaryDirectory() as td:
            out=Path(td)/'shared.json'
            result=d.prepare_shared(out,NOW,lambda:bank,getter)
            self.assertIn('GUNCEL_DVM_DOSYASI_YOK_404',result['eng.1'])
            self.assertEqual(len(json.loads(out.read_text())['history']['eng.1']),1)
            self.assertEqual(len(bank['gecmis']),1)

    def test_club_aliases_preserve_espn_names_and_deduplicate(self):
        day=NOW.date()-timedelta(days=2)
        pairs=[('eng.1','Arsenal FC','Arsenal','Brighton & Hove Albion FC','Brighton and Hove Albion'),('esp.1','Club Atlético de Madrid','Atlético Madrid','Real Betis Balompié','Real Betis'),('fra.1','Olympique Lyonnais','Lyon','Olympique de Marseille','Marseille'),('ita.1','FC Internazionale Milano','Inter Milan','SSC Napoli','Napoli'),('ned.1','PSV','PSV Eindhoven','AFC Ajax','Ajax'),('por.1','Sport Lisboa e Benfica','Benfica','Sporting Clube de Portugal','Sporting CP'),('ger.1','FC Bayern München','Bayern Munich','1. FC Köln','FC Cologne')]
        for league,h,eh,a,ea in pairs:
            with self.subTest(league=league):
                events={'espn':self.event(day,eh,ea)}
                rows=[self.row(day,h,a,league=league),self.row(day-timedelta(days=14),h,a,league=league),self.row(day-timedelta(days=14),eh,ea,league=league)]
                audit=d.reconcile_history(events,rows,league,NOW,90)
                self.assertEqual((audit['dvm_eslesen'],audit['dvm_eklenen'],audit['dvm_belirsiz']),(1,1,0))
                self.assertEqual(len(events),2)
                self.assertEqual(d._event_row(list(events.values())[1])[1:3],(eh,ea))
    def test_alias_collision_and_conflict_blocked(self):
        day=NOW.date()-timedelta(days=2)
        events={'a':self.event(day,'Arsenal','Chelsea'),'b':self.event(day-timedelta(days=14),'Arsenal FC','Everton')}
        audit=d.reconcile_history(events,[self.row(day,'Arsenal FC','Chelsea FC')],'eng.1',NOW,90)
        self.assertEqual(audit['dvm_belirsiz'],1)
        self.assertEqual(len(events),2)
        events={'a':self.event(day,'Arsenal','Chelsea')}
        audit=d.reconcile_history(events,[self.row(day,'Arsenal FC','Chelsea FC',score=(9,1))],'eng.1',NOW,90)
        self.assertEqual(audit['dvm_celiski'],1)
        self.assertEqual(len(events),1)

    def test_bad_timestamp_cannot_hide_behind_local_date(self):
        day=NOW.date()-timedelta(days=2)
        row=self.row(day)
        row['yerel_tarih']=day.isoformat()
        for bad in ('invalid', day.isoformat()+'T12:00:00', (day-timedelta(days=30)).isoformat()):
            row['tarih']=bad
            self.assertIsNone(d._history_row(row,'eng.1',NOW,90))
        row['tarih']=day.isoformat()
        self.assertIsNotNone(d._history_row(row,'eng.1',NOW,90))

    def test_quarantine_covers_alias_and_adjacent_day(self):
        day=NOW.date()-timedelta(days=3)
        bank={'gecmis':{'x':self.row(day,'Arsenal FC','Chelsea FC')},'fikstur':{},'karantina':{'x':[{}]}}
        def getter(url):
            if '/en.1.json' not in url: raise OSError('offline')
            return {'matches':[{'date':(day+timedelta(days=1)).isoformat(),'team1':'Arsenal','team2':'Chelsea','score':{'ft':[2,1]}}]}
        with tempfile.TemporaryDirectory() as td:
            out=Path(td)/'shared.json'
            d.prepare_shared(out,NOW,lambda:bank,getter)
            self.assertEqual(json.loads(out.read_text())['history']['eng.1'],[])

    def test_invalid_reference_blocks_injection(self):
        day=NOW.date()-timedelta(days=2)
        event=self.event(day)
        event['competitions'][0]['competitors'][0]['score']='-1'
        events={'bad':event}
        audit=d.reconcile_history(events,[self.row(day-timedelta(days=14))],'eng.1',NOW,90)
        self.assertEqual(audit['dvm_eklenen'],0)
        self.assertEqual(len(events),1)

    def test_deferred_no_injection(self):
        day=NOW.date()-timedelta(days=2)
        events={'espn':self.event(day)}
        for league in d.ADAY_LIGLER:
            audit=d.reconcile_history(events,[self.row(day,league=league)],league,NOW,90)
            self.assertEqual(audit['dvm_eklenen'],0)
        self.assertEqual(len(events),1)

if __name__=='__main__': unittest.main()
