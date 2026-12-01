"""Read-only OpenLigaDB bridge. ESPN remains authoritative for its own leagues."""
import json
import os
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.request import Request, urlopen
from dunya_veri_merkezi.dogrulama import normalize, tarih_dogrula, skor_dogrula, pasif_arsiv_ligi, sezon_dogrula
from gol_modeli import bos_takim

LIG = 'ger.3'
AD = 'Almanya 3. Liga'
PREFIX = LIG + '|dvm-ol-'
BANK = Path(__file__).resolve().parent / 'dunya_veri_merkezi' / 'veri_bankasi.json'
ARCHIVE = Path(__file__).resolve().parent / 'v18_tahmin_arsivi.json'


def fetch(path):
    with urlopen(Request('https://api.openligadb.de/' + path, headers={'User-Agent':'TIPSTER-PRO-V18'}), timeout=25) as response:
        return json.load(response)


def parse(m):
    try:
        if m.get('leagueShortcut') != 'bl3': return None
        ident = m['matchID']
        if type(ident) is not int or ident <= 0:
            return None
        h, a = m['team1']['teamName'], m['team2']['teamName']
        dt = datetime.fromisoformat(m['matchDateTimeUTC'].replace('Z','+00:00'))
        dt = (dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).astimezone(timezone.utc)
        if not dt or not isinstance(h,str) or not isinstance(a,str) or not normalize(h) or not normalize(a) or normalize(h)==normalize(a):
            return None
        # Provider field is explicitly UTC, including naive values.
        row = dict(id=PREFIX+str(ident), lig_kodu=LIG, lig=AD, ev_sahibi=h, deplasman=a, tarih=dt.isoformat(), kaynak='OpenLigaDB')
        if m['matchIsFinished'] is True:
            scores = [s for s in m.get('matchResults',[]) if s.get('resultTypeID')==2]
            if len(scores)!=1: return None
            hg, ag = scores[0]['pointsTeam1'],scores[0]['pointsTeam2']
            if not skor_dogrula(hg) or not skor_dogrula(ag): return None
            row.update(durum='FINISHED',ev_gol=hg,dep_gol=ag)
        elif m['matchIsFinished'] is False and not m.get('matchResults'):
            row['durum']='SCHEDULED'
        else: return None
        return row
    except (KeyError,TypeError,ValueError,AttributeError): return None


def snapshot(now, getter=fetch):
    year=now.year if now.month>=7 else now.year-1
    payload=getter('getmatchdata/bl3/'+str(year))
    if not isinstance(payload,list): raise ValueError('OpenLigaDB invalid list')
    rows={}; conflicts=set(); keys={}
    for raw in payload:
        r=parse(raw)
        if r is None or str(raw.get('leagueSeason'))!=str(year): continue
        i=r['id']; k=(r['tarih'][:10],normalize(r['ev_sahibi']),normalize(r['deplasman']))
        if i in rows and rows[i]!=r: conflicts.add(i)
        if k in keys and keys[k]!=i: conflicts.update((i,keys[k]))
        keys[k]=i; rows[i]=r
    return [r for i,r in rows.items() if i not in conflicts]


def atomic(path, data):
    p=Path(path); tmp=p.with_suffix(p.suffix+'.dvm.tmp')
    tmp.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8'); os.replace(tmp,p)


def read_bank():
    b=json.loads(BANK.read_text(encoding='utf-8'))
    if b.get('surum')!='DVM-1.0' or b.get('ana_sistem_baglantisi') is not False or any(not isinstance(b.get(k),dict) for k in ('gecmis','fikstur','karantina')):
        raise ValueError('DVM bank schema invalid')
    return b


def bank_check(rows, bank):
    # A live source is required for eligibility. The immutable bank is a second
    # check, not a source of stale fixtures or synthetic ESPN identifiers.
    by_id=defaultdict(list)
    blocked=set()
    for field in ('gecmis','fikstur'):
        for k,m in bank[field].items():
            if not isinstance(m,dict) or m.get('lig_kodu')!=LIG or m.get('kaynak')!='OpenLigaDB': continue
            i=PREFIX+str(m.get('kaynak_id',''))
            if k in bank['karantina']: blocked.add(i)
            by_id[i].append(m)
    accepted=[]; confirmed=0; conflicts=0
    for r in rows:
        records=by_id.get(r['id'],[])
        conflict=r['id'] in blocked
        for m in records:
            if any(normalize(m.get(k))!=normalize(r[k]) for k in ('ev_sahibi','deplasman')): conflict=True
            if m.get('durum')=='FINISHED' and (r['durum']!='FINISHED' or (m.get('ev_gol'),m.get('dep_gol'))!=(r['ev_gol'],r['dep_gol'])): conflict=True
        if conflict: conflicts+=1;continue
        if records: confirmed+=1
        accepted.append(r)
    return accepted,dict(banka_eslesen=confirmed,banka_celiski=conflicts)


def espn_owns_league(archive_path=ARCHIVE):
    if not archive_path.exists(): return False
    records=json.loads(archive_path.read_text(encoding='utf-8'))
    if not isinstance(records,list): raise ValueError('archive schema invalid')
    return any(isinstance(r,dict) and (r.get('mac') or {}).get('lig_kodu')==LIG and not str(r.get('kimlik','')).startswith(PREFIX) for r in records)


def prepare(fixture_path, snapshot_path, now=None, getter=fetch, bank_reader=read_bank):
    now=now or datetime.now(timezone.utc)
    fixture=json.loads(Path(fixture_path).read_text(encoding='utf-8'))
    end=tarih_dogrula(fixture['aralik_bitis_utc'])
    if end is None or end<=now: raise ValueError('invalid fixture window')
    # Never blend two providers for a league in this first production bridge.
    from fikstur_yeni import LIGLER
    if espn_owns_league() or LIG in LIGLER or any(m.get('lig_kodu')==LIG for m in fixture['maclar']):
        print('DVM: ESPN owns ger.3, skipped'); return 0
    rows=snapshot(now,getter)
    rows, check=bank_check(rows,bank_reader())
    print('DVM BANK CHECK:',check)
    future=[r for r in rows if r['durum']=='SCHEDULED' and now<tarih_dogrula(r['tarih'])<end]
    history=[r for r in rows if r['durum']=='FINISHED' and tarih_dogrula(r['tarih'])+timedelta(hours=3)<now]
    if not future or len(history)<10: print('DVM: no eligible fixture/history'); return 0
    atomic(snapshot_path,dict(created=now.isoformat(),history=history,bank_check=check))
    fixture['maclar'].extend(future); fixture['maclar'].sort(key=lambda r:(r['tarih'],r['lig_kodu']))
    fixture['mac_sayisi']=len(fixture['maclar']); fixture.setdefault('lig_sayilari',{})[LIG]=len(future)
    atomic(fixture_path,fixture)
    print('DVM: ger.3 fixtures',len(future),'history',len(history)); return len(future)


def history(now, days):
    data=json.loads(Path(os.environ['DVM_SNAPSHOT']).read_text(encoding='utf-8'))
    created=tarih_dogrula(data['created'])
    if created is None or not now-timedelta(hours=2)<=created<=now+timedelta(minutes=5): raise ValueError('stale DVM snapshot')
    teams=defaultdict(bos_takim); seen=set(); count=0
    for r in sorted(data['history'],key=lambda r:r['tarih']):
        dt=tarih_dogrula(r['tarih']); h,a=r['ev_sahibi'],r['deplasman']; hg,ag=r['ev_gol'],r['dep_gol']
        if r['id'] in seen or not r['id'].startswith(PREFIX) or r['lig_kodu']!=LIG or r['durum']!='FINISHED' or not dt or not now-timedelta(days=days)<=dt<now-timedelta(hours=3) or not skor_dogrula(hg) or not skor_dogrula(ag): continue
        seen.add(r['id']); count+=1
        for name,gf,ga,side in ((h,hg,ag,'ev'),(a,ag,hg,'dep')):
            t=teams[name]; t['mac']+=1;t['attigi']+=gf;t['yedigi']+=ga;t[side+'_mac']+=1;t[side+'_attigi']+=gf;t[side+'_yedigi']+=ga;t['son_maclar'].append((gf,ga))
    return dict(teams),dict(tamamlanmis_mac=count,hata_gunu=0,sorgu_gunu=days,banka_eklenen=0,dvm_eklenen=count,dvm_banka_kontrol=data.get('bank_check',{}))


def results(archive,now,getter=fetch):
    out={}; requests=0
    for rec in sorted((r for r in archive if isinstance(r,dict)), key=lambda r: str((r.get('mac') or {}).get('tarih','')), reverse=True):
        if not isinstance(rec,dict): continue
        key=rec.get('kimlik',''); m=rec.get('mac') or {}; start=tarih_dogrula(m.get('tarih'))
        if not isinstance(key,str) or not key.startswith(PREFIX) or not key[len(PREFIX):].isdigit() or m.get('id')!=key or m.get('lig_kodu')!=LIG or rec.get('durum')=='DOGRULANDI' or not start or start+timedelta(hours=3)>now: continue
        if requests>=20:
            print('DVM: result query limit reached'); break
        requests+=1
        try:
            r=parse(getter('getmatchdata/'+key[len(PREFIX):]))
            if not r or r['id']!=key or r['durum']!='FINISHED' or r['tarih']!=start.isoformat() or any(normalize(r[k])!=normalize(m.get(k)) for k in ('ev_sahibi','deplasman')): continue
            h,a=r['ev_gol'],r['dep_gol'];out[key]=dict(ev_gol=h,dep_gol=a,toplam_gol=h+a,skor=f'{h}-{a}',durum='TAMAMLANDI',kaynak='OpenLigaDB')
        except OSError as exc:
            print('DVM result source unavailable:',key,exc); break
        except (ValueError,TypeError,KeyError) as exc:
            print('DVM result invalid:',key,exc)
    return out


def report(fixture_path, model_path, panel_path, output, now=None, bank_reader=read_bank):
    now=now or datetime.now(timezone.utc)
    b=bank_reader(); grouped={}; passive=0; quarantined=len(b['karantina'])
    for field in ('gecmis','fikstur'):
        for key,m in b[field].items():
            if not isinstance(m,dict): continue
            if pasif_arsiv_ligi(m.get('lig_kodu')):
                if field=='gecmis': passive+=1
                continue
            if key in b['karantina'] or not sezon_dogrula(m.get('sezon')): continue
            code=m.get('lig_kodu'); entry=grouped.setdefault(code,dict(gecmis=0,fikstur=0,haftalik_fikstur=0))
            entry[field]+=1
            if field=='fikstur':
                t=tarih_dogrula(m.get('tarih'))
                if t and now<t<=now+timedelta(days=7):entry['haftalik_fikstur']+=1
    catalog=json.loads((BANK.parent/'lig_haritasi.json').read_text(encoding='utf-8'))
    labels={r['kod']:r['ulke']+' '+r['lig'] for r in catalog['ligler']}
    for code,entry in grouped.items(): entry['ad']=labels.get(code,code)
    f=json.loads(Path(fixture_path).read_text(encoding='utf-8'));m=json.loads(Path(model_path).read_text(encoding='utf-8'));p=json.loads(Path(panel_path).read_text(encoding='utf-8'))
    for rows,name in ((f['maclar'],'fikstur'),(m['tahminler'],'model'),(p['tahminler'],'panel')):
        for row in rows:
            code=row.get('lig_kodu')
            if code not in grouped: continue
            entry=grouped[code]
            field=('canli_' if str(row.get('id','')).startswith(PREFIX) else 'espn_')+name
            entry[field]=entry.get(field,0)+1
    atomic(output,dict(surum='DVM-KOPRU-1',rapor_utc=now.isoformat(),banka_utc=b.get('guncelleme'),pasif_gecmis=passive,karantina=quarantined,ligler=grouped,notlar='Banka kayitlari arsiv kapasitesidir; canli model ve panel sayilari yalniz OpenLigaDB ger.3 koprusudur. Diger ligler mevcut ESPN akisinda kalir.'))


if __name__=='__main__':
    import sys
    if sys.argv[1]=='--report': report(*sys.argv[2:])
    else: prepare(sys.argv[1],sys.argv[2])
