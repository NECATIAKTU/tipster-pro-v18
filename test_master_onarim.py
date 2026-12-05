import unittest, json, tempfile, subprocess, sys
from pathlib import Path
from datetime import datetime,timezone,timedelta
from unittest.mock import patch
import v18_sonuc_takip as v
from test_v18_sonuc_takip import result_event, match, NOW
from top_elit_motoru import valid_history
from master_denetim import audit
class Master(unittest.TestCase):
    def test_special_status_rejected(self):
        for status in ('STATUS_FINAL_PEN','STATUS_FINAL_AET','STATUS_CANCELED','STATUS_POSTPONED','STATUS_ABANDONED',None):
            e=result_event(); e['status']['type']['name']=status; self.assertIsNone(v._completed_event(e))
        self.assertIsNotNone(v._completed_event(result_event()))
    def test_conflict_sticky(self):
        m=match(start=NOW-timedelta(days=1));r={'kimlik':m['id'],'mac':m,'durum':'BEKLIYOR'}
        payloads=iter([{'events':[result_event(hg=2)]},{'events':[result_event(hg=3)]},{'events':[result_event(hg=2)]}])
        self.assertEqual(v.espn_sonuclari([r],fetch=lambda *_:next(payloads),now=NOW),{})
    def test_invalid_score(self):
        r={'durum':'DOGRULANDI','mac':{'tarih':NOW.isoformat(),'hesaplama_zamani_utc':(NOW-timedelta(hours=2)).isoformat()},'kilit_zamani_utc':(NOW-timedelta(hours=1)).isoformat(),'sonuc_dogrulama_zamani_utc':(NOW+timedelta(hours=3)).isoformat(),'sonuc':{'ev_gol':2,'dep_gol':1,'toplam_gol':3,'skor':'2-1'}}
        self.assertTrue(valid_history(r));r['sonuc']['skor']='3-1';self.assertFalse(valid_history(r))
    def test_audit_empty(self):
        self.assertEqual(audit([],NOW)['arsiv'],0)
    def test_audit_duplicate(self):
        m=match();r={'kimlik':m['id'],'mac':m,'durum':'BEKLIYOR'}
        self.assertEqual(len(audit([r,r],NOW)['inceleme']),2)
if __name__=='__main__':unittest.main()
