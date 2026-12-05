"""Read-only shadow evaluation; never changes published predictions."""
import argparse, datetime as dt, json, math, statistics, pathlib, collections, urllib.request
import derin_veri_v1 as v1
import derin_veri_xg_v2 as v2
P=pathlib.Path
LEAGUES=dict(zip(['Eredivisie','Major League Soccer','Bundesliga','La Liga','Premier League','Serie A','Ligue 1','Primeira Liga','Championship','J1 League','UEFA Europa League','UEFA Champions League'],['ned.1','usa.1','ger.1','esp.1','eng.1','ita.1','fra.1','por.1','eng.2','jpn.1','uefa.europa','uefa.champions']))
LINES=(1.5,2.5,3.5,4.5,5.5,6.5)
def key(s): return v2.norm(str(s))
def index(rows):
    out=collections.defaultdict(list)
    for r in rows:
        league=LEAGUES.get(r['league'])
        if not league: continue
        for s,o in [('home','away'),('away','home')]:
            out[league,key(r[s])].append((dt.date.fromisoformat(r['date']),s,r[s+'_xg'],r[o+'_xg'],r[s+'_goals']))
    return out
def profile(idx,league,team,cutoff,venue=None):
    aliases = {'ned.1': {'ajax amsterdam': 'ajax', 'fc utrecht': 'utrecht'}}
    team_key = aliases.get(league, {}).get(key(team), key(team))
    rows=sorted((r for r in idx.get((league,team_key),[]) if r[0]<cutoff and (venue is None or r[1]==venue)),reverse=True)

    def avg(n):
        a=rows[:n]
        return {'n':len(a),'xg':statistics.mean(r[2] for r in a),'xga':statistics.mean(r[3] for r in a),'finishing_delta':statistics.mean(r[4]-r[2] for r in a)} if a else None
    return {'last5':avg(5),'last10':avg(10),'latest':rows[0][0].isoformat() if rows else None}
def tail(lam,line):
    return max(0,min(1,1-math.exp(-lam)*sum(lam**k/math.factorial(k) for k in range(int(line)+1))))
def compare(r,idx,lag):
    m=r['mac']; created=v1.date(m.get('hesaplama_zamani_utc')); league=m.get('lig_kodu')
    if not created: return None
    cutoff=created.date()-dt.timedelta(days=lag)
    h=profile(idx,league,m.get('ev_sahibi'),cutoff); a=profile(idx,league,m.get('deplasman'),cutoff)
    if any(not p['last10'] or p['last10']['n']<5 or (created.date()-dt.date.fromisoformat(p['latest'])).days>35 for p in (h,a)): return None
    lam=(h['last10']['xg']+a['last10']['xga']+a['last10']['xg']+h['last10']['xga'])/2
    scores=[]
    for line in LINES:
        p=v1.number((r.get('olasiliklar') or {}).get(f'{line}_ust'))
        if p is None or p>100: continue
        old=p/100; new=.75*old+.25*tail(lam,line); y=int(r['sonuc']['toplam_gol']>line)
        scores.append((line,old,new,y))
    return scores

def report(root,xg,espn):
    idx=index(xg); raw=v1.read(root/'v18_dogrulanan_sonuclar.json')['kayitlar']; counts=collections.Counter(r.get('kimlik') for r in raw); valid=[r for r in raw if counts[r.get('kimlik')]==1 and v1.verified(r)]
    metrics={}; coverage={}; now=dt.datetime.now(dt.timezone.utc); today=now.date()
    for lag in (7,14):
        pairs=[s for r in valid for s in (compare(r,idx,lag) or [])]; coverage[str(lag)]=len(pairs)
        metrics[str(lag)]={}
        for line in LINES:
            q=[s for s in pairs if s[0]==line]; n=len(q)
            if n: metrics[str(lag)][str(line)]={'n':n,'baseline_brier':statistics.mean((o-y)**2 for _,o,p,y in q),'shadow_brier':statistics.mean((p-y)**2 for _,o,p,y in q)}
    stats=collections.defaultdict(list)
    byid={r['kimlik']:r for r in valid}
    for ident,obs in espn.get('observations',{}).items():
        if ident not in byid: continue
        m=byid[ident]['mac']; league=m.get('lig_kodu')
        for side,field in [('home','ev_sahibi'),('away','deplasman')]:
            stats[league,key(m[field])].append({'id':ident,**obs['teams'][side]})
    teams=[]
    for league,team in sorted(set(idx)|set(stats)):
        data=stats.get((league,team),[]); summary={}
        for f in ('shots','sot','saves','save_rate_proxy'):
            vals=[r[f] for r in data if r.get(f) is not None]; summary[f]={'n':len(vals),'mean':statistics.mean(vals) if vals else None}
        teams.append({'league':league,'team':team,'xg':profile(idx,league,team,today),'home':profile(idx,league,team,today,'home'),'away':profile(idx,league,team,today,'away'),'espn':summary})
    upcoming=[]
    for r in raw:
        m=r.get('mac',{}); t=v1.date(m.get('tarih'))
        if not t or t<=now or counts[r.get('kimlik')]!=1: continue
        k=m.get('lig_kodu'); upcoming.append({'id':r['kimlik'],'home':m.get('ev_sahibi'),'away':m.get('deplasman'),'profiles':[profile(idx,k,m.get(f),today) for f in ('ev_sahibi','deplasman')]})
    return {'version':'DERIN-VERI-V3-SHADOW','integrated':False,'source':v2.SOURCE,'source_url':v2.URL,'verified':len(valid),'xg_matches':len(xg),'latest_xg':max((r['date'] for r in xg),default=None),'espn_coverage':espn.get('coverage_both_teams',{}),'espn_errors':espn.get('errors',{}),'team_profiles':teams,'upcoming':upcoming,'paired_metrics':metrics,'notes':['Historical xG snapshot publication times unavailable: 7/14-day lag is a sensitivity assumption, not proof of historical availability.','ESPN current observations excluded from historical scoring. Exact normalized names only, no fuzzy joins.','Brier lower is better; not a prospective validation. No probabilities published. Individual player data unavailable.']}
def main():
    p=argparse.ArgumentParser(); p.add_argument('--root',type=P,default=P('.'));p.add_argument('--output',type=P,default=P('derin_veri_v3_raporu.json'));p.add_argument('--espn-limit',type=int,default=20);p.add_argument('--csv',type=P);a=p.parse_args()
    if not 0<=a.espn_limit<=60 or a.output.name!='derin_veri_v3_raporu.json' or a.output.exists(): p.error('invalid limit or output')
    if a.csv: raw=a.csv.read_text(encoding='utf-8-sig')
    else:
        with urllib.request.urlopen(v2.URL,timeout=45) as f: b=f.read(20_000_001)
        if len(b)>20_000_000: raise ValueError('source too large')
        raw=b.decode('utf-8-sig')
    now=dt.datetime.now(dt.timezone.utc); xg,rejected=v2.parse(raw,now.date()); espn=v1.run(a.root,a.espn_limit,now); r=report(a.root,xg,espn);r['rejected']=rejected;v1.write_new(a.output,r);print(json.dumps({k:v for k,v in r.items() if k not in ('team_profiles','upcoming','espn_errors')},ensure_ascii=False))
if __name__=='__main__': main()
