"""Read-only OpenLigaDB bridge. ESPN remains authoritative for its own leagues."""
import json
import os
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError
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


# 16 enabled leagues; three historical-only candidates are deferred.
DVM_LIGLER = frozenset({
    'eng.1','eng.2','eng.3','eng.4','ger.1','ger.2','ger.3',
    'esp.1','esp.2','ita.1','ita.2','fra.1','fra.2','ned.1','por.1',
    'sco.1', 'fin.1', 'rou.1',

})
ADAY_LIGLER = frozenset({'hun.1','cze.1','cro.1'})


def _history_day(value):
    dt = tarih_dogrula(value, sadece_tarih=True)
    return dt.date() if isinstance(dt, datetime) else dt


def _history_row(m, league, now, days):
    """A date-only final score may support form, but never create a kickoff."""
    if not isinstance(m, dict) or m.get('lig_kodu') != league or league not in DVM_LIGLER or pasif_arsiv_ligi(league):
        return None
    if m.get('durum') != 'FINISHED' or not sezon_dogrula(m.get('sezon')):
        return None
    if m.get('kaynak') not in ('OpenLigaDB','OpenFootball','OpenFootball-Europe'):
        return None
    day = _history_day(m.get('yerel_tarih') or m.get('tarih'))
    if not day or not (now.date()-timedelta(days=days) <= day < now.date()):
        return None
    # Reject malformed/naive timestamps even when a valid local date exists.
    raw_date = m.get('tarih')
    dt = tarih_dogrula(raw_date)
    raw_day = _history_day(raw_date)
    if raw_day is None or abs((day - raw_day).days) > 1:
        return None
    if dt and not now-timedelta(days=days)<=dt<now-timedelta(hours=3):
        return None
    if not dt and raw_day != day:
        return None
    year = day.year if league == 'fin.1' else (day.year if day.month >= 7 else day.year-1)
    if int(m['sezon'][:4]) != year:
        return None
    h,a = m.get('ev_sahibi'),m.get('deplasman')
    hg,ag = m.get('ev_gol'),m.get('dep_gol')
    if not isinstance(h,str) or not isinstance(a,str) or not normalize(h) or not normalize(a) or normalize(h)==normalize(a) or not skor_dogrula(hg) or not skor_dogrula(ag):
        return None
    return (day,h,a,hg,ag)


def _event_row(e):
    try:
        c=e['competitions'][0]['competitors']
        h=next(x for x in c if x['homeAway']=='home'); a=next(x for x in c if x['homeAway']=='away')
        day=_history_day(e.get('date'))
        if not day: return None
        hg, ag = int(h['score']), int(a['score'])
        hn, an = h['team']['displayName'], a['team']['displayName']
        if not isinstance(hn,str) or not isinstance(an,str) or not normalize(hn) or not normalize(an) or normalize(hn)==normalize(an) or not skor_dogrula(hg) or not skor_dogrula(ag):
            return None
        return (day,hn,an,hg,ag)
    except (KeyError,TypeError,ValueError,IndexError,StopIteration): return None


# Only explicit club aliases and conventional club-affix variants; no fuzzy guesses.
_CLUB_ALIASES = {
 'eng.1': [('Brighton & Hove Albion','Brighton and Hove Albion','Brighton'),('Wolverhampton Wanderers','Wolves'),('Tottenham Hotspur','Tottenham'),('Newcastle United','Newcastle'),('Manchester United','Man United'),('Manchester City','Man City')],
 'eng.2': [('Queens Park Rangers','QPR'),('West Bromwich Albion','West Brom'),('Sheffield United','Sheffield Utd'),('Wolverhampton Wanderers','Wolves')],
 'esp.1': [('Club Atlético de Madrid','Atlético Madrid','Atlético de Madrid'),('RC Celta de Vigo','Celta Vigo'),('RCD Espanyol de Barcelona','Espanyol'),('Rayo Vallecano de Madrid','Rayo Vallecano'),('Real Betis Balompié','Real Betis'),('Real Sociedad de Fútbol','Real Sociedad'),('CA Osasuna','Osasuna'),('Real Racing Club de Santander','Racing Santander'),('RC Deportivo La Coruña','Deportivo La Coruña'),('Athletic Club','Athletic Bilbao')],
 'fra.1': [('Olympique Lyonnais','Lyon'),('Olympique de Marseille','Marseille'),('Paris Saint-Germain','PSG'),('RC Strasbourg Alsace','Strasbourg'),('Racing Club de Lens','Lens','RC Lens'),('Stade Brestois 29','Brest'),('Stade Rennais FC 1901','Rennes','Stade Rennais'),('Lille OSC','Lille'),('Angers SCO','Angers'),('ES Troyes AC','Troyes'),('OGC Nice','Nice'),('AJ Auxerre','Auxerre')],
 'ger.1': [('FC Bayern München','Bayern Munich'),('1. FC Köln','FC Cologne','Cologne'),('1. FSV Mainz 05','Mainz','Mainz 05'),('Bayer 04 Leverkusen','Bayer Leverkusen'),('Borussia Mönchengladbach','Borussia Monchengladbach','Gladbach'),('SV Werder Bremen','Werder Bremen'),('TSG Hoffenheim','Hoffenheim'),('SV 07 Elversberg','Elversberg'),('SC Paderborn 07','Paderborn'),('Hamburger SV','Hamburg')],
 'ger.2': [('1. FC Heidenheim 1846','Heidenheim'),('1. FC Nürnberg','Nurnberg'),('DSC Arminia Bielefeld','Arminia Bielefeld'),('SV Darmstadt 98','Darmstadt'),('SpVgg Greuther Fürth','Greuther Furth'),('Hertha BSC','Hertha Berlin'),('Karlsruher SC','Karlsruher'),('VfL Bochum','Bochum'),('VfL Osnabrück','Osnabruck'),('VfL Wolfsburg','Wolfsburg')],
 'ita.1': [('FC Internazionale Milano','Internazionale','Inter Milan','Inter'),('ACF Fiorentina','Fiorentina'),('Atalanta BC','Atalanta'),('Bologna FC 1909','Bologna'),('Cagliari Calcio','Cagliari'),('Como 1907','Como'),('Genoa CFC','Genoa'),('Parma Calcio 1913','Parma'),('SS Lazio','Lazio'),('SSC Napoli','Napoli'),('US Lecce','Lecce'),('US Sassuolo Calcio','Sassuolo'),('Udinese Calcio','Udinese'),('Frosinone Calcio','Frosinone'),('AC Milan','Milan')],
 'ned.1': [('Feyenoord Rotterdam','Feyenoord'),('FC Twente 65','Twente'),('NEC','NEC Nijmegen'),('AZ','AZ Alkmaar'),('PSV','PSV Eindhoven'),('SBV Excelsior','Excelsior'),('SC Cambuur-Leeuwarden','Cambuur'),('Telstar 1963','Telstar'),('Willem II Tilburg','Willem II')],
 'por.1': [('Sport Lisboa e Benfica','Benfica','SL Benfica'),('Sporting Clube de Portugal','Sporting CP','Sporting Lisbon'),('Sporting Clube de Braga','Braga','SC Braga'),('CF Estrela da Amadora','Estrela Amadora','Estrela'),('Vitória Guimarães','Vitoria de Guimaraes'),('GD Estoril Praia','Estoril'),('Casa Pia AC','Casa Pia'),('CD Santa Clara','Santa Clara'),('CD Nacional','Nacional')],
}

def _club_key(name):
    words=normalize(name).split()
    affixes={'fc','afc','cf','sc','ac','sv','vfb','vfl','us','as','rc','cd','ud','bc','cfc'}
    while len(words)>1 and words[0] in affixes: words.pop(0)
    while len(words)>1 and words[-1] in affixes: words.pop()
    return ' '.join(words)

def _club_identity(league,name):
    key=_club_key(name)
    hits={i for i,group in enumerate(_CLUB_ALIASES.get(league,())) if key in {_club_key(x) for x in group}}
    return ('alias',next(iter(hits))) if len(hits)==1 else ('name',key)

def reconcile_history(events, rows, league, now, days):
    """Conservative cross-provider merge, preserving ESPN identities and chronology.

    Unknown or ambiguous team aliases are rejected. Same pair within seven days
    is never inserted twice; same-team dates within one day also block insertion.
    Conflicts retain the existing ESPN record and are reported, not overwritten.
    """
    audit=dict(dvm_aday=0,dvm_eslesen=0,dvm_celiski=0,dvm_belirsiz=0,dvm_eklenen=0)
    if league not in DVM_LIGLER or league==LIG: return audit
    # If any existing event has no date, a safe cross-source comparison is impossible.
    reference=[_event_row(e) for e in events.values()]
    if not reference or any(r is None for r in reference):
        audit['dvm_belirsiz']=len(rows); return audit
    names=defaultdict(set)
    for _,h,a,_,_ in reference:
        names[_club_identity(league,h)].add(h); names[_club_identity(league,a)].add(a)
    candidates=defaultdict(set)
    explicit=set()
    for m in rows:
        r=_history_row(m,league,now,days)
        if not r: continue
        day,h,a,hg,ag=r
        signature=(day,_club_identity(league,h),_club_identity(league,a))
        candidates[signature].add((hg,ag))
        if not m.get("yalnizca_dogrulama"):
            explicit.add((signature,(hg,ag)))
    audit['dvm_aday']=len(candidates)
    for (day,hn,an), scores in sorted(candidates.items()):
        if len(scores)!=1:
            audit['dvm_celiski']+=1; continue
        if hn==an or len(names.get(hn,()))!=1 or len(names.get(an,()))!=1:
            audit['dvm_belirsiz']+=1; continue
        h=next(iter(names[hn])); a=next(iter(names[an])); hg,ag=next(iter(scores))
        near=[r for r in reference if abs((r[0]-day).days)<=7 and {_club_identity(league,r[1]),_club_identity(league,r[2])}=={hn,an}]
        if near:
            if len(near)==1 and near[0][1:]==(h,a,hg,ag) and abs((near[0][0]-day).days)<=1:
                audit['dvm_eslesen']+=1
            else: audit['dvm_celiski']+=1
            continue
        if ((day,hn,an),(hg,ag)) not in explicit:
            audit['dvm_belirsiz']+=1; continue
        if any(abs((r[0]-day).days)<=1 and {_club_identity(league,r[1]),_club_identity(league,r[2])}&{hn,an} for r in reference):
            audit['dvm_belirsiz']+=1; continue
        key='dvm-history|'+league+'|'+day.isoformat()+'|'+normalize(h)+'|'+normalize(a)
        events[key]={'id':key,'date':day.isoformat(),'competitions':[{'competitors':[
            {'homeAway':'home','team':{'displayName':h},'score':str(hg)},
            {'homeAway':'away','team':{'displayName':a},'score':str(ag)}]}]}
        reference.append((day,h,a,hg,ag)); audit['dvm_eklenen']+=1
    return audit


def shared_history(league, now, days, events):
    audit=dict(dvm_aday=0,dvm_eslesen=0,dvm_celiski=0,dvm_belirsiz=0,dvm_eklenen=0)
    if league not in DVM_LIGLER or league==LIG or os.getenv('TIPSTER_DVM_TUM_LIGLER')!='1': return audit
    try:
        data=json.loads(Path(os.environ['DVM_SHARED_SNAPSHOT']).read_text(encoding='utf-8'))
        created=tarih_dogrula(data['created'])
        if not created or not now-timedelta(hours=2)<=created<=now+timedelta(minutes=5): raise ValueError('stale shared snapshot')
        return reconcile_history(events,data['history'].get(league,[]),league,now,days)
    except (OSError,KeyError,TypeError,ValueError,AttributeError) as exc:
        return {**audit,'dvm_hata':str(exc)}


def prepare_shared(output, now=None, bank_reader=None, getter=None):
    """Read-only snapshot: bank history + current free source scores, never stale fixtures.

    Deferred leagues are not queried. No fixture times or scores are inferred.
    """
    from concurrent.futures import ThreadPoolExecutor
    from urllib.parse import quote
    now=now or datetime.now(timezone.utc)
    bank=(bank_reader or read_bank)()
    catalog=json.loads((BANK.parent/'lig_haritasi.json').read_text(encoding='utf-8'))
    year=now.year if now.month>=7 else now.year-1
    season=f'{year}-{(year+1)%100:02d}'
    grouped={code:[] for code in sorted(DVM_LIGLER)}
    # Quarantine is authoritative even when the live source repeats a record.
    blocked=set()
    for field in ('gecmis','fikstur'):
        for k,m in bank[field].items():
            if not isinstance(m,dict): continue
            code=m.get('lig_kodu'); day=_history_day(m.get('yerel_tarih') or m.get('tarih'))
            if code not in grouped or not day: continue
            signature=(code,day,_club_identity(code,m.get('ev_sahibi')),_club_identity(code,m.get('deplasman')))
            if k in bank['karantina']: blocked.add(signature)
            elif field=='gecmis' and _history_row(m,code,now,180): grouped[code].append(m)
    def load(url):
        if getter: return getter(url)
        with urlopen(Request(url,headers={'User-Agent':'TIPSTER-PRO-V18'}),timeout=12) as response:
            return json.load(response)
    def source(code):
        configs = catalog['kaynak_eslestirmeleri'].get(code, [])
        if not configs:
            return code, [], 'KAYNAK_ESLESTIRMESI_BEKLIYOR'
        cfg=configs[0]; name=cfg['kaynak']; rows=[]

        try:
            if name=='OpenLigaDB':
                shortcut=cfg['kaynak_kodu']; payload=load(f'https://api.openligadb.de/getmatchdata/{shortcut}/{year}')
                if not isinstance(payload,list): raise ValueError('source list invalid')
                for m in payload:
                    if m.get('leagueShortcut')!=shortcut or str(m.get('leagueSeason'))!=str(year) or m.get('matchIsFinished') is not True: continue
                    scores=[x for x in m.get('matchResults',[]) if x.get('resultTypeID')==2]
                    if len(scores)!=1: continue
                    rows.append(dict(lig_kodu=code,sezon=str(year),kaynak=name,durum='FINISHED',tarih=m.get('matchDateTimeUTC','')[:10],ev_sahibi=m['team1']['teamName'],deplasman=m['team2']['teamName'],ev_gol=scores[0]['pointsTeam1'],dep_gol=scores[0]['pointsTeam2']))
            else:
                if name=='OpenFootball-Europe':
                    filename=cfg['dosya'].replace(cfg['sezon'],season)
                    url='https://openfootball.github.io/europe/'+quote(filename,safe='')
                else:
                    url='https://raw.githubusercontent.com/openfootball/football.json/master/'+season+'/'+quote(cfg['dosya'],safe='')
                payload=load(url)
                if not isinstance(payload,dict) or not isinstance(payload.get('matches'),list): raise ValueError('source list invalid')
                for m in payload['matches']:
                    if not isinstance(m,dict): continue
                    score=m.get('score')
                    # Bare arrays exist in upstream JSON but are not explicitly FT.
                    # Allow corroboration only; do not inject them as new results.
                    ft=score.get('ft') if isinstance(score,dict) else score
                    if not isinstance(ft,list) or len(ft)!=2: continue
                    if not all(skor_dogrula(x) for x in ft): continue
                    rows.append(dict(lig_kodu=code,sezon=season,kaynak=name,durum='FINISHED',tarih=m.get('date'),ev_sahibi=m.get('team1'),deplasman=m.get('team2'),ev_gol=ft[0],dep_gol=ft[1],yalnizca_dogrulama=isinstance(score,list)))
            valid=[m for m in rows if _history_row(m,code,now,180)]
            return code,valid,('GUNCEL_GECMIS_VAR' if valid else 'GUNCEL_GECMIS_YOK')
        except HTTPError as exc:
            if exc.code == 404:
                # A missing current-season file is not a completed season or a valid empty feed.
                return code,[], 'GUNCEL_DVM_DOSYASI_YOK_404; ESPN_AKISI_KORUNDU'
            return code,[],f'KAYNAK_HATASI: HTTP {exc.code}'
        except (OSError,ValueError,TypeError,KeyError,AttributeError,IndexError) as exc:
            return code,[],f'KAYNAK_HATASI: {str(exc)[:180]}'
    statuses={}
    # ger.3 keeps its already tested live bridge; other feeds are queried independently.
    with ThreadPoolExecutor(max_workers=6) as pool:
        for code,rows,status in pool.map(source,sorted(DVM_LIGLER-{LIG})):
            grouped[code].extend(rows); statuses[code]=status
    for code,rows in grouped.items():
        def quarantined(m):
            day=_history_day(m.get('yerel_tarih') or m.get('tarih'))
            if day is None: return True
            h=_club_identity(code,m.get('ev_sahibi')); a=_club_identity(code,m.get('deplasman'))
            return any((code,day+timedelta(days=offset),x,y) in blocked
                       for offset in (-1,0,1) for x,y in ((h,a),(a,h)))
        grouped[code]=[m for m in rows if not quarantined(m)]
    statuses[LIG]='BAGIMSIZ_OPENLIGADB_KOPRUSU'
    atomic(output,dict(created=now.isoformat(),history=grouped,statuses=statuses))
    print('DVM 16 LIG:',json.dumps({code:{'gecmis_adayi':len(grouped[code]),'durum':statuses[code]} for code in sorted(grouped)},ensure_ascii=False))
    return statuses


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
    for code in sorted(DVM_LIGLER): grouped.setdefault(code,dict(gecmis=0,fikstur=0,haftalik_fikstur=0))
    for code,entry in grouped.items(): entry['ad']=labels.get(code,code)
    try:
        shared=json.loads(Path(os.environ['DVM_SHARED_SNAPSHOT']).read_text(encoding='utf-8'))
    except (OSError,KeyError,ValueError,TypeError): shared={}
    for code,entry in grouped.items():
        entry['kaynak_durumu']='BEKLEMEDE' if code in ADAY_LIGLER else shared.get('statuses',{}).get(code,'KAYNAK_DENETIMI_YOK')
    f=json.loads(Path(fixture_path).read_text(encoding='utf-8'));m=json.loads(Path(model_path).read_text(encoding='utf-8'));p=json.loads(Path(panel_path).read_text(encoding='utf-8'))
    for rows,name in ((f['maclar'],'fikstur'),(m['tahminler'],'model'),(p['tahminler'],'panel')):
        for row in rows:
            code=row.get('lig_kodu')
            if code not in grouped: continue
            entry=grouped[code]
            field=('canli_' if str(row.get('id','')).startswith(PREFIX) else 'espn_')+name
            entry[field]=entry.get(field,0)+1
    for code,entry in grouped.items():
        audit=m.get('lig_denetimi',{}).get(code,{})
        for key in ('dvm_aday','dvm_eslesen','dvm_celiski','dvm_belirsiz','dvm_eklenen','dvm_hata'):
            if key in audit: entry[key]=audit[key]
    atomic(output,dict(surum='DVM-KOPRU-1',rapor_utc=now.isoformat(),banka_utc=b.get('guncelleme'),pasif_gecmis=passive,karantina=quarantined,ligler=grouped,notlar='16 lig kaynak denetimindedir. Macaristan, Cekya ve Hirvatistan beklemede. ger.3 bagimsiz fikstur, diger liglerde ESPN kimligi ve dogrulanmis DVM gecmis verisi kullanilir. Kaynak yoksa tahmin uydurulmaz.'))


if __name__=='__main__':
    import sys
    if sys.argv[1]=='--shared': prepare_shared(sys.argv[2])
    elif sys.argv[1]=='--report': report(*sys.argv[2:])
    else: prepare(sys.argv[1],sys.argv[2])
