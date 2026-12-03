"""Offline V18 research. No network, no archive writes, no production activation."""
import argparse
import json
import math
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from gol_modeli import bos_takim, mac_analizi, poisson_ust, negatif_binom_ust

LINES = range(1, 7)

def utc(value):
    try:
        d = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
        return d.astimezone(timezone.utc) if d.tzinfo else None
    except (ValueError, TypeError):
        return None

def teams_from(rows):
    teams = defaultdict(bos_takim)
    for _, h, a, hg, ag in rows:
        for team, venue, gf, ga in ((h, 'ev', hg, ag), (a, 'dep', ag, hg)):
            t = teams[team]
            t['mac'] += 1; t['attigi'] += gf; t['yedigi'] += ga
            t[venue+'_mac'] += 1; t[venue+'_attigi'] += gf; t[venue+'_yedigi'] += ga
            t['son_maclar'].append((gf, ga))
    return teams

def candidate(rows, h, a):
    """Regularized league/venue attack-defense, opponent-adjusted form.
    All rows must precede prediction. The constants are hypotheses, not fitted wins.
    """
    teams = teams_from(rows)
    if len(rows)<20 or min(teams[h]['mac'],teams[a]['mac'])<5:
        raise ValueError('Yetersiz gecmis')
    # Shrink extreme scores only in the candidate; raw scores remain untouched.
    mu_h=(sum(min(r[3],6) for r in rows)+8*1.45)/(len(rows)+8)
    mu_a=(sum(min(r[4],6) for r in rows)+8*1.15)/(len(rows)+8)
    mu=(mu_h+mu_a)/2
    hist=defaultdict(list)
    for _, x,y,gf,ga in rows:
        hist[x].append((y,True,min(gf,6),min(ga,6)))
        hist[y].append((x,False,min(ga,6),min(gf,6)))
    def raw(t, field):
        seq=hist[t]; return (sum(x[field] for x in seq)+8*mu)/(len(seq)+8)/mu
    def strength(t, venue, field):
        seq=hist[t]; adjusted=[]
        for opp, home, gf,ga in seq:
            base=(mu_h if home else mu_a) if field==2 else (mu_a if home else mu_h)
            opposite=raw(opp,3 if field==2 else 2)
            adjusted.append((home,(gf if field==2 else ga)/max(.25,base*opposite)))
        general=(sum(v for _,v in adjusted)+8)/(len(adjusted)+8)
        local=[v for home,v in adjusted if home==venue]
        venue_rate=(sum(local)+6*general)/(len(local)+6)
        recent=adjusted[-15:]; weights=[.5**((len(recent)-1-i)/7) for i in range(len(recent))]
        form=(sum(w*v for w,(_,v) in zip(weights,recent))+6*venue_rate)/(sum(weights)+6)
        return max(.25,min(3,.7*venue_rate+.3*form))
    lh=mu_h*strength(h,True,2)*strength(a,False,3)
    la=mu_a*strength(a,False,2)*strength(h,True,3)
    # Blend a small, shrunk empirical zero-goal component with independent Poisson.
    def zeros(t,field):
        seq=hist[t]; return (sum(x[field]==0 for x in seq)+10*math.exp(-mu))/(len(seq)+10)
    def pmf(lam,z,k):
        p0=math.exp(-lam); z=.85*p0+.15*z
        return z if k==0 else (1-z)*math.exp(-lam)*lam**k/math.factorial(k)/max(1e-12,1-p0)
    zh=(zeros(h,2)+zeros(a,3))/2; za=(zeros(a,2)+zeros(h,3))/2
    p=[max(0,min(1,1-sum(pmf(lh,zh,i)*pmf(la,za,j) for i in range(k+1) for j in range(k+1-i)))) for k in LINES]
    return p

def metrics(pairs):
    if not pairs: return {'n':0}
    return {'n':len(pairs),'brier':round(sum((p-y)**2 for p,y in pairs)/len(pairs),6),
            'log_loss':round(-sum(y*math.log(max(1e-9,p))+(1-y)*math.log(max(1e-9,1-p)) for p,y in pairs)/len(pairs),6)}

def replay(bank):
    leagues=defaultdict(dict); conflicts=defaultdict(set)
    for r in bank['gecmis'].values():
        t=utc(r.get('tarih')); h=r.get('ev_sahibi'); a=r.get('deplasman'); hg=r.get('ev_gol'); ag=r.get('dep_gol')
        if r.get('durum')!='FINISHED' or not t or not h or not a or h==a or any(type(x)!=int or not 0<=x<=30 for x in (hg,ag)): continue
        lig=r.get('lig_kodu'); key=(t.date(),h,a); val=(t,h,a,hg,ag)
        if key in leagues[lig] and leagues[lig][key][3:]!=val[3:]: conflicts[lig].add(key)
        leagues[lig][key]=val
    base=defaultdict(list); new=defaultdict(list); count=0
    for lig, records in leagues.items():
        rows=sorted(v for k,v in records.items() if k not in conflicts[lig]); previous=[]
        for t,h,a,hg,ag in rows:
            # Previous UTC dates only, 90-day rolling history. No same-day scores.
            past=[r for r in previous if t.date()-timedelta(days=90)<=r[0].date()<t.date()]
            previous.append((t,h,a,hg,ag))
            if t.year<2025 or len(past)<20: continue
            teams=teams_from(past)
            if min(teams[h]['mac'],teams[a]['mac'])<5: continue
            old=mac_analizi(h,a,teams); cand=candidate(past,h,a); count+=1
            for k,p in zip(LINES,cand):
                y=int(hg+ag>k); base[k].append((old[f'{k+.5:.1f}_ust']/100,y));new[k].append((p,y))
    return {'mac':count,'cizgiler':{str(k+.5):{'eski':metrics(base[k]),'aday':metrics(new[k])} for k in LINES}}

def calibration_replay(records):
    valid=[]; seen=set()
    for r in records:
        m=r.get('mac') or {}; t=utc(m.get('tarih')); c=utc(m.get('hesaplama_zamani_utc')); lock=utc(r.get('kilit_zamani_utc')); v=utc(r.get('sonuc_dogrulama_zamani_utc')); g=(r.get('sonuc') or {}).get('toplam_gol'); ident=r.get('kimlik')
        if not ident or ident in seen or r.get('durum')!='DOGRULANDI' or not all((t,c,lock,v)) or not c<=lock<t<=v or type(g)!=int or g<0: continue
        p=m.get('tahmin') or {}; ps=[p.get(f'{k+.5:.1f}_ust') for k in LINES]
        if not all(type(x) in (int,float) and math.isfinite(x) and 0<=x<=100 for x in ps): continue
        seen.add(ident);valid.append((c,v,g,ps))
    valid.sort(); old=defaultdict(list); new=defaultdict(list); n=0
    for c,v,g,ps in valid:
        train=[r for r in valid if r[1]<c]
        if len(train)<50: continue
        n+=1; corrected=[]
        for j,pct in enumerate(ps):
            p=pct/100; subset=[r for r in train if int(r[3][j]//10)==int(pct//10)]
            delta=sum(int(r[2]>j+1)-r[3][j]/100 for r in subset)/(len(subset)+40)
            corrected.append(max(0,min(1,p+delta)))
        for j,p in enumerate(corrected):
            if j: p=min(p,corrected[j-1]);corrected[j]=p
            y=int(g>j+1);old[j+1].append((ps[j]/100,y));new[j+1].append((p,y))
    return {'gecerli':len(valid),'test_mac':n,'cizgiler':{str(k+.5):{'eski':metrics(old[k]),'aday':metrics(new[k])} for k in LINES}}

def calibration_audit(records):
    """Offline, pre-calculation outcomes only. No production promotion."""
    grouped=defaultdict(list)
    for r in records:
        m=r.get('mac') or {}; ident=r.get('kimlik'); t=utc(m.get('tarih')); c=utc(m.get('hesaplama_zamani_utc')); lock=utc(r.get('kilit_zamani_utc')); v=utc(r.get('sonuc_dogrulama_zamani_utc')); s=r.get('sonuc') or {}; g=s.get('toplam_gol')
        if not ident or ident!=m.get('id') or r.get('durum')!='DOGRULANDI' or not all((t,c,lock,v)) or not c<=lock<t<=v or type(g)!=int or g<0: continue
        if any(type(s.get(k))!=int or s[k]<0 for k in ('ev_gol','dep_gol')) or s['ev_gol']+s['dep_gol']!=g: continue
        ps=[(m.get('tahmin') or {}).get(f'{k+.5:.1f}_ust') for k in LINES]
        if not all(type(x) in (float,int) and math.isfinite(x) and 0<=x<=100 for x in ps) or ps!=sorted(ps,reverse=True): continue
        grouped[ident].append((c,v,g,tuple(x/100 for x in ps)))
    valid=[]; conflicts=0
    for rows in grouped.values():
        if len(set(rows))!=1: conflicts+=1; continue
        valid.append(rows[0])
    valid.sort(); results=defaultdict(lambda:defaultdict(list)); bins=defaultdict(lambda:[0,0,0.0]); count=0
    for c,v,g,ps in valid:
        train=[r for r in valid if r[1]<c]
        if len(train)<50: continue
        count+=1; candidate=[]
        for j,p in enumerate(ps):
            # Conservative global residual in log-odds space; fixed prior, no tuning.
            residual=sum(int(r[2]>j+1)-r[3][j] for r in train)/(len(train)+100)
            q=max(.001,min(.999,p)); logit=math.log(q/(1-q)); offset=max(-.35,min(.35,residual/max(.05,q*(1-q))))
            candidate.append(1/(1+math.exp(-logit-offset)))
        for j,p in enumerate(ps):
            if j: candidate[j]=min(candidate[j],candidate[j-1])
            y=int(g>j+1); k=str(j+1.5)
            results[k]['v18'].append((p,y)); results[k]['aday'].append((candidate[j],y))
            b=bins[(k,min(9,int(p*10)))]; b[0]+=1;b[1]+=y;b[2]+=p
    return {'gecerli_mac':len(valid),'celiskili_kimlik':conflicts,'test_mac':count,'aktif':False,'cizgiler':{k:{name:metrics(rows) for name,rows in groups.items()} for k,groups in results.items()},'olasilik_dilimleri':[{'cizgi':k,'alt_yuzde':i*10,'n':n,'model':round(100*s/n,2),'gercek':round(100*w/n,2)} for (k,i),(n,w,s) in sorted(bins.items())]}

def main():
    p=argparse.ArgumentParser();p.add_argument('--root',default='.');a=p.parse_args();root=Path(a.root)
    bank=json.loads((root/'dunya_veri_merkezi/veri_bankasi.json').read_text()); records=json.loads((root/'v18_dogrulanan_sonuclar.json').read_text())['kayitlar']
    print(json.dumps({'model_pilot':replay(bank),'kalibrasyon_pilot':calibration_replay(records),'kalibrasyon_denetimi':calibration_audit(records),'aktif':False},ensure_ascii=False,indent=2))
if __name__=='__main__': main()
