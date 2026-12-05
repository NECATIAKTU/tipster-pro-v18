#!/usr/bin/env python3
"""Independent read-only TIPSTER V18 data pilot. Python 3.11, stdlib only."""
import argparse, collections, datetime as dt, json, math, os, re, time
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.parse import urlencode
UTC=dt.timezone.utc
FIELDS={'xg':('expectedgoals','xg'),'shots':('totalshots','shots'),'sot':('shotsontarget','shotson target'),'saves':('saves','goalsaves')}
STATUS=('STATUS_FULL_TIME','STATUS_FINAL')
def date(s):
    try:
        v=dt.datetime.fromisoformat(s.replace('Z','+00:00')); return v.astimezone(UTC) if v.tzinfo else None
    except (TypeError,ValueError,AttributeError): return None

def number(v):
    try:
        n=float(v); return n if math.isfinite(n) and n>=0 and not isinstance(v,bool) else None
    except (ValueError,TypeError): return None

def read(p): return json.loads(Path(p).read_text(encoding='utf-8'))
def write_new(p,data):
    with Path(p).open('x',encoding='utf-8') as f: json.dump(data,f,ensure_ascii=False,indent=2,allow_nan=False)

def normalized(s): return re.sub(r'[^a-z0-9]','',str(s).lower())
def verified(r):
    m=r.get('mac',{}); t=date(m.get('tarih')); c=date(m.get('hesaplama_zamani_utc')); k=date(r.get('kilit_zamani_utc')); v=date(r.get('sonuc_dogrulama_zamani_utc')); s=r.get('sonuc') or {}; h=s.get('ev_gol'); a=s.get('dep_gol')
    return bool(r.get('durum')=='DOGRULANDI' and not r.get('skor_uyarisi') and all((t,c,k,v)) and c<=k<t<=v and type(h) is int and type(a) is int and min(h,a)>=0 and s.get('toplam_gol')==h+a and s.get('skor')==f'{h}-{a}')

def parse_summary(data, event):
    header=data.get('header') or {}; comps=header.get('competitions') or []
    if str(header.get('id'))!=event or len(comps)!=1: raise ValueError('event identity mismatch')
    comp=comps[0]; status=(comp.get('status') or {}).get('type') or {}
    if status.get('completed') is not True or status.get('name') not in STATUS: raise ValueError('not verified full time')
    sides={str(c.get('team',{}).get('id')):c.get('homeAway') for c in comp.get('competitors',[])}
    if len(sides)!=2 or set(sides.values())!={'home','away'} or 'None' in sides: raise ValueError('team identity mismatch')
    out={}
    for team in (data.get('boxscore') or {}).get('teams',[]):
        side=sides.get(str(team.get('team',{}).get('id')))
        if side is None or side in out: raise ValueError('boxscore mismatch')
        stats=collections.defaultdict(list)
        for s in team.get('statistics',[]):
            stats[normalized(s.get('name'))].append(number(s.get('value',s.get('displayValue'))))
        row={}
        for field,aliases in FIELDS.items():
            vals=[v for a in aliases for v in stats.get(normalized(a),[]) if v is not None]
            row[field]=vals[0] if vals and len(set(vals))==1 else None
        out[side]=row
    if set(out)!={'home','away'}: raise ValueError('missing team statistics')
    for side,other in [('home','away'),('away','home')]:
        r=out[side]; r['xga']=out[other]['xg']; r['save_rate_proxy']=None
        s=r['saves']; faced=out[other]['sot']
        if s is not None and faced and 0<=s<=faced: r['save_rate_proxy']=round(s/faced,4)
    return out

def fetch_summary(ident):
    league,event=ident.split('|')
    if not re.fullmatch(r'[a-zA-Z0-9.]+',league) or not event.isdigit(): raise ValueError('invalid ESPN id')
    url=f'https://site.api.espn.com/apis/site/v2/sports/soccer/{league}/summary?'+urlencode({'event':event})
    with urlopen(Request(url,headers={'User-Agent':'TIPSTER-PRO-DERIN-PILOT/1.0'}),timeout=10) as resp:
        raw=resp.read(4_000_001)
        if len(raw)>4_000_000: raise ValueError('response too large')
    return {'source':url,'observed_at':dt.datetime.now(UTC).isoformat(),'teams':parse_summary(json.loads(raw),event)}

def history_features(rows,m,cutoff):
    result={}; league=m.get('lig_kodu'); kickoff=date(m.get('tarih'))
    for side,key in [('home','ev_sahibi'),('away','deplasman')]:
        team=m.get(key); games=[]
        for r in rows:
            q=r['mac']; t=date(q['tarih']); v=date(r['sonuc_dogrulama_zamani_utc'])
            if q.get('lig_kodu')!=league or t>=cutoff or v>cutoff or not team: continue
            if team==q.get('ev_sahibi'): g,a=r['sonuc']['ev_gol'],r['sonuc']['dep_gol']
            elif team==q.get('deplasman'): g,a=r['sonuc']['dep_gol'],r['sonuc']['ev_gol']
            else: continue
            games.append((t,g,a))
        games.sort(reverse=True); recent=games[:10]; n=len(recent)
        result[side]={'sample':n,'goals_for_avg':round(sum(g for _,g,a in recent)/n,3) if n else None,'goals_against_avg':round(sum(a for _,g,a in recent)/n,3) if n else None,'points_per_game':round(sum(3 if g>a else 1 if g==a else 0 for _,g,a in recent)/n,3) if n else None,'rest_days_since_last_verified_league_match':round((kickoff-games[0][0]).total_seconds()/86400,2) if games and kickoff else None}
    return result

def run(root,limit,now,fetch=fetch_summary):
    records=read(root/'v18_dogrulanan_sonuclar.json')['kayitlar']; counts=collections.Counter(r.get('kimlik') for r in records); valid=[r for r in records if counts[r.get('kimlik')]==1 and verified(r) and date(r['sonuc_dogrulama_zamani_utc'])<=now]; valid.sort(key=lambda r:date(r['mac']['tarih']),reverse=True)
    observations={}; errors={}; coverage=collections.Counter()
    for r in valid[:limit]:
        ident=r['kimlik']
        try:
            obs=fetch(ident); observations[ident]=obs
            for field in ('xg','xga','shots','sot','saves','save_rate_proxy'):
                if all(obs['teams'][side].get(field) is not None for side in ('home','away')): coverage[field]+=1
        except (OSError,ValueError,KeyError,TypeError) as e: errors[ident]=str(e)[:250]
        time.sleep(.15)
    upcoming=[]
    for r in records:
        m=r.get('mac') or {}; t=date(m.get('tarih'))
        if not t or t<=now or counts[r.get('kimlik')]!=1: continue
        upcoming.append({'id':r['kimlik'],'kickoff':m['tarih'],'league':m.get('lig_kodu'),'home':m.get('ev_sahibi'),'away':m.get('deplasman'),'features':history_features(valid,m,now)})
    return {'version':'DERIN-VERI-V1-PILOT','as_of':now.isoformat(),'source_verified_rows':len(valid),'upcoming':sorted(upcoming,key=lambda r:r['kickoff']),'requests_attempted':min(limit,len(valid)),'coverage_both_teams':dict(coverage),'observations':observations,'errors':errors,'not_available':['individual_goalkeeper','first_choice_goalkeeper_absence','forward_absence','defender_absence','injuries_suspensions','predicted_lineup','points_pressure','relegation_pressure','title_pressure','coach_tactics'],'notes':['Team saves proxy is not individual goalkeeper quality. Rest uses verified league matches only; other competitions may be missing.','Historical ESPN observations fetched now are not pre-match historical snapshots. Do not use for retrospective prediction claims.','No model probabilities or original archives modified.']}

def main():
    p=argparse.ArgumentParser();p.add_argument('--root',type=Path,default=Path('.'));p.add_argument('--output',type=Path,required=True);p.add_argument('--espn-limit',type=int,default=0);p.add_argument('--now');a=p.parse_args()
    if not 0<=a.espn_limit<=60: p.error('limit 0..60')
    if a.output.exists(): p.error('output already exists')
    now=date(a.now) if a.now else dt.datetime.now(UTC)
    if now is None: p.error('invalid time')
    if a.espn_limit and a.now: p.error('network collection requires real current time')
    if not a.output.name.startswith('derin_veri_') or a.output.suffix!='.json': p.error('use separate derin_veri_*.json output')
    report=run(a.root,a.espn_limit,now);write_new(a.output,report);print('Verified:',report['source_verified_rows'],'Upcoming:',len(report['upcoming']),'Coverage:',report['coverage_both_teams'],'Errors:',len(report['errors']))
if __name__=='__main__': main()
