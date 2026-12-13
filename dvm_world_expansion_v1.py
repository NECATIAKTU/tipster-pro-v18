"""Read-only source audit; never activates leagues or changes predictions."""
import argparse
import collections
import datetime as dt
import gzip
import json
import re
import time
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlparse, urlencode, quote
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent
UTC = dt.timezone.utc
ESPN = 'https://site.api.espn.com/apis/site/v2/sports/soccer/'
OL = 'https://api.openligadb.de/'
OF = 'https://openfootball.github.io/'
ISO = dict(zip('al ad am at az by be ba bg hr cy cz dk en ee fo fi fr ge de gi gr hu is il it kz xk lv lt lu mt md me mk nl ni no pl pt ie ro ru sm sc rs sk si es se ch tr ua wa ar bo br ca cl co cr ec sv gt hn mx ni pa py pe us uy ve bz'.split(), 'alb and arm aut aze blr bel bih bul cro cyp cze den eng est fro fin fra geo ger gib gre hun isl isr ita kaz kos lva ltu lux mlt mda mne mkd ned nir nor pol por irl rou rus smr sco srb svk svn esp swe sui tur ukr wal arg bol bra can chi col crc ecu slv gua hon mex nic pan par per usa uru ven blz'.split()))

def read(url):
    with urlopen(Request(url, headers={'User-Agent':'TIPSTER-DVM-WORLD/1.0','Accept-Encoding':'gzip'}), timeout=20) as r:
        raw=r.read(30_000_001)
        if len(raw)>30_000_000: raise ValueError('response too large')
        if r.headers.get('Content-Encoding')=='gzip': raw=gzip.decompress(raw)
        return raw.decode('utf-8-sig')

def get(url): return json.loads(read(url))

def kickoff(s):
    try:
        x=dt.datetime.fromisoformat(s.replace('Z','+00:00'))
        return x.astimezone(UTC) if x.tzinfo else None
    except (ValueError,AttributeError,TypeError): return None

def score(x): return type(x) is int and 0<=x<=99

def row(day, home, away, hg=None, ag=None, start=None, ident=None):
    if not isinstance(home,str) or not isinstance(away,str): return None
    home,away=home.strip(),away.strip()
    if not home or not away or home.casefold()==away.casefold(): return None
    if not isinstance(day,dt.date): return None
    if hg is not None or ag is not None:
        if not(score(hg) and score(ag)): return None
        status='FINISHED'
    elif start is not None: status='SCHEDULED'
    else: status='SAAT_BEKLIYOR'
    return dict(tarih=day.isoformat(),baslama_utc=start.isoformat() if start else None,ev_sahibi=home,deplasman=away,ev_gol=hg,dep_gol=ag,durum=status,kaynak_id=ident)

def summarize(rows,now):
    unique={}; conflicts=set()
    for r in filter(None,rows):
        k=(r['tarih'],r['ev_sahibi'].casefold(),r['deplasman'].casefold())
        if k in unique and unique[k]!=r: conflicts.add(k)
        unique[k]=r
    history=[]; future=[]; unknown=[]; teams=set()
    for k,r in unique.items():
        if k in conflicts: continue
        day=dt.date.fromisoformat(r['tarih']); age=(now.date()-day).days
        start=kickoff(r['baslama_utc'])
        if r['durum']=='FINISHED' and 1<=age<=365: history.append(r)
        elif r['durum']=='SCHEDULED' and start and now<start<=now+dt.timedelta(days=30): future.append(r)
        elif r['durum']=='SAAT_BEKLIYOR' and 0<=-age<=30: unknown.append(r)
        else: continue
        teams.update((r['ev_sahibi'],r['deplasman']))
    return dict(takimlar=sorted(teams),takim_sayisi=len(teams),gecmis150=sum((now.date()-dt.date.fromisoformat(r['tarih'])).days<=150 for r in history),gecmis365=len(history),fikstur=len(future),saat_bekleyen=len(unknown),celiski=len(conflicts),gecmis=history,gelecek=future,saat_bekleyen_maclar=unknown)

class Links(HTMLParser):
    def __init__(self): super().__init__(); self.links=[]
    def handle_starttag(self,tag,attrs):
        if tag=='a':
            href=dict(attrs).get('href','')
            if href: self.links.append(href)

def of_links(html,base,year):
    parser=Links(); parser.feed(html); out=set()
    for href in parser.links:
        u=urljoin(base,href); a=urlparse(u)
        if a.hostname!='openfootball.github.io' or not a.path.endswith('.json'): continue
        if not a.path.startswith(urlparse(base).path): continue
        if not any(str(y) in a.path for y in (year,year-1,year-2)): continue
        out.add(u)
    return sorted(out)

def parse_of(data):
    for m in data.get('matches',[]):
        try:
            day=dt.date.fromisoformat(m['date']); h=m['team1']; a=m['team2']; ft=(m.get('score') or {}).get('ft')
            if isinstance(ft,list) and len(ft)==2 and all(score(x) for x in ft): yield row(day,h,a,*ft)
            elif ft is None: yield row(day,h,a)
        except (ValueError,KeyError,TypeError,AttributeError): continue

def parse_ol(data,code,season):
    for m in data:
        try:
            if m['leagueShortcut']!=code or str(m['leagueSeason'])!=str(season): continue
            start=kickoff(m['matchDateTimeUTC']); h=m['team1']['teamName']; a=m['team2']['teamName']
            if not start: continue
            results=m.get('matchResults') or []
            if m['matchIsFinished'] is True:
                final=[x for x in results if x.get('resultTypeID')==2]
                if len(final)==1 and score(final[0]['pointsTeam1']) and score(final[0]['pointsTeam2']): yield row(start.date(),h,a,final[0]['pointsTeam1'],final[0]['pointsTeam2'],start,str(m['matchID']))
            elif m['matchIsFinished'] is False and not results: yield row(start.date(),h,a,start=start,ident=str(m['matchID']))
        except (ValueError,KeyError,TypeError,AttributeError): continue

def parse_espn(data,code):
    if not any(l.get('slug')==code for l in data.get('leagues',[])): raise ValueError('league identity not verified')
    for e in data.get('events',[]):
        try:
            start=kickoff(e['date']); status=e['status']['type']; c=e['competitions'][0]['competitors']; h=next(x for x in c if x['homeAway']=='home'); a=next(x for x in c if x['homeAway']=='away')
            if not start: continue
            names=(h['team']['displayName'],a['team']['displayName'])
            if status.get('completed') is True: yield row(start.date(),*names,int(h['score']),int(a['score']),start,str(e['id']))
            elif status.get('state')=='pre' and status.get('completed') is False: yield row(start.date(),*names,start=start,ident=str(e['id']))
        except (ValueError,KeyError,TypeError,StopIteration,AttributeError): continue

def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--output',default='dvm_world_expansion_report_v1.json'); args=ap.parse_args()
    now=dt.datetime.now(UTC); cat=json.loads((ROOT/'dvm_world_catalog_v1.json').read_text()); scope=set(cat['federasyonlar']['avrupa']+cat['federasyonlar']['amerika']); out={'created':now.isoformat(),'automatic_activation':False,'catalog':cat,'sources':[],'errors':[],'openligadb_catalog':[]}
    def capture(source, key, name, rows, mapped=None, **extra):
        s=summarize(rows,now); out['sources'].append(dict(source=source,key=key,name=name,lig_kodu=mapped,**s,**extra)); print(source,key,s['takim_sayisi'],s['gecmis150'],s['gecmis365'],s['fikstur'],flush=True)
    def error(source,key,e): out['errors'].append(dict(source=source,key=key,error=str(e))); print('ERROR',source,key,str(e),flush=True)
    def save():
        p=Path(args.output); tmp=p.with_suffix('.tmp'); tmp.write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf-8'); tmp.replace(p)
    # Discover actual advertised ESPN slugs, not guessed league codes.
    try:
        catalog=get(ESPN.rstrip('/')); leagues=catalog.get('leagues',[])
        if not leagues: raise ValueError('league catalog schema unavailable')
        codes={l['slug']:l.get('name',l['slug']) for l in leagues if isinstance(l,dict) and isinstance(l.get('slug'),str) and l['slug'].split('.')[0] in scope and re.fullmatch(r'[a-z0-9.]+',l['slug'])}
        out['espn_catalog']=codes
    except Exception as e: error('ESPN','catalog',e); codes={}
    # Proven previous candidates remain testable even if the directory is unavailable.
    for l in cat['onceki_tarama']:
        if l['durum'] in ('KAYNAK_ERISIMI_VAR','SADECE_GECMIS_VAR'): codes.setdefault(l['lig_kodu'],l['lig'])
    for code,name in sorted(codes.items()):
        rows=[]; failed=0
        for offset in range(-365,31,30):
            a=now.date()+dt.timedelta(days=offset); b=min(a+dt.timedelta(days=29),now.date()+dt.timedelta(days=30)); url=ESPN+code+'/scoreboard?'+urlencode({'dates':a.strftime('%Y%m%d')+'-'+b.strftime('%Y%m%d'),'limit':500})
            try:
                data=get(url)
                if len(data.get('events',[]))>=500: raise ValueError('result limit reached; incomplete range')
                rows.extend(parse_espn(data,code))
            except Exception as e: failed+=1; error('ESPN',code,e); break
            time.sleep(.4)
        capture('ESPN',code,name,rows,code,incomplete=bool(failed),license_review=True); save()
    try:
        catalog=get(OL+'getavailableleagues'); assert isinstance(catalog,list)
        current=[l for l in catalog if str(l.get('leagueSeason')) in (str(now.year),str(now.year-1))]; out['openligadb_catalog']=[{k:l.get(k) for k in ('leagueName','leagueShortcut','leagueSeason','leagueId')} for l in current]
        # Only known mappings are eligible for match audit; unknown catalog entries need review.
        mapping={'bl1':'ger.1','bl2':'ger.2','bl3':'ger.3'}
        for l in current:
            code=l.get('leagueShortcut'); season=l.get('leagueSeason')
            if code not in mapping: continue
            try: capture('OpenLigaDB',f'{code}/{season}',l.get('leagueName'),parse_ol(get(OL+'getmatchdata/'+quote(code,safe='')+'/'+str(season)),code,season),mapping[code],license_review=True)
            except Exception as e: error('OpenLigaDB',str(code),e)
        save()
    except Exception as e: error('OpenLigaDB','catalog',e)
    for region in ('europe','south-america','world'):
        base=OF+region+'/'
        try: links=of_links(read(base),base,now.year)
        except Exception as e: error('OpenFootball',region,e); continue
        for url in links:
            # Published filenames use country+season identifiers. Unmapped files are not accepted.
            filename=urlparse(url).path.rsplit('/',1)[-1]; m=re.search(r'_([a-z]{2})(\d+)\.json$',filename)
            if not m or ISO.get(m[1]) not in scope: continue
            code=ISO[m[1]]+'.'+m[2]
            try:
                data=get(url); capture('OpenFootball',url,data.get('name',filename),parse_of(data),None,lig_adayi=code,license_review=False)
            except Exception as e: error('OpenFootball',url,e)
            time.sleep(.2)
        save()
    out['status']='AUDIT_ONLY'; save(); print('REPORT',args.output, 'sources',len(out['sources']), 'errors',len(out['errors']))

if __name__=='__main__': main()
