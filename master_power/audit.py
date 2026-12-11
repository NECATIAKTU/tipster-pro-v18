"""Read-only audit of the V18 snapshot. Standard library only."""
import argparse, json, math, hashlib
from pathlib import Path
from collections import Counter, defaultdict
from datetime import datetime

LINES = [f'{i}.5' for i in range(1,7)]
def read(p):
    return json.loads(p.read_text(encoding='utf-8'))
def timestamp(s):
    d=datetime.fromisoformat(s.replace('Z','+00:00'))
    if d.tzinfo is None: raise ValueError('timezone missing')
    return d

def audit(root):
    issues=Counter(); examples=defaultdict(list); metrics=defaultdict(lambda:[0,0.,0.,0.]); counts=Counter()
    def flag(kind,key):
        issues[kind]+=1
        if len(examples[kind])<5: examples[kind].append(key)
    def timecheck(lock,kick,key):
        try:
            if timestamp(lock)>=timestamp(kick): flag('late_lock',key)
        except (ValueError,TypeError,AttributeError): flag('invalid_timestamp',key)
    def probabilities(values,scale,key):
        try:
            p=[float(values[l])/scale for l in LINES]
            if any(not math.isfinite(x) or not 0<=x<=1 for x in p): raise ValueError()
        except (KeyError,TypeError,ValueError): flag('invalid_probability',key); return None
        if any(a+1e-9<b for a,b in zip(p,p[1:])): flag('nonmonotone_probability',key)
        return p
    def score_metrics(group,p,total):
        for l,x in zip(LINES,p):
            y=int(total>float(l)); a=metrics[group+'|'+l]; a[0]+=1; a[1]+=x; a[2]+=y; a[3]+=(x-y)**2
    seen=set(); locked=defaultdict(lambda:[0,0])
    for r in read(root/'v18_tahmin_arsivi.json'):
        counts['v18']+=1; key=r['kimlik']; m=r['mac']
        if key in seen: flag('duplicate_v18',key)
        seen.add(key); timecheck(r.get('kilit_zamani_utc'),m.get('tarih'),key)
        p=probabilities({l:r.get('olasiliklar',{}).get(l+'_ust') for l in LINES},100,key)
        total=(r.get('sonuc') or {}).get('toplam_gol')
        if r.get('durum')=='DOGRULANDI' and isinstance(total,int) and total>=0:
            counts['v18_resolved']+=1
            if p is not None: score_metrics('V18',p,total)
            choice=str(r.get('kilitli_secim','')).split()[0:1]
            if choice and choice[0] in LINES:
                a=locked[choice[0]]; a[0]+=1; a[1]+=int(total>float(choice[0]))
    seen=set(); engines=Counter(); paths=sorted((root/'olympus_lab/archive/predictions_parts').glob('*.json'))
    legacy=root/'olympus_lab/archive/predictions.json'
    if legacy.exists(): paths.insert(0,legacy)
    if not paths: flag('missing_olympus_archive','archive')
    for path in paths:
        for key,r in read(path).items():
            if key in seen: flag('duplicate_olympus',key)
            seen.add(key); counts['olympus']+=1; engines[r['engine']]+=1
            if path!=legacy and hashlib.sha256(key.encode()).hexdigest()[:2]!=path.stem: flag('wrong_shard',key)
            timecheck(r.get('locked_at'),r.get('kickoff'),key)
            p=probabilities(r.get('probabilities',{}),1,key)
            try:
                dist=r['distribution']; mass=sum(float(x[2]) for x in dist)
                if not math.isfinite(mass) or abs(mass-1)>1e-6 or any(not math.isfinite(float(x[2])) or float(x[2])<0 for x in dist): flag('invalid_distribution',key)
                if p is not None and any(abs(sum(x[2] for x in dist if x[0]+x[1]>float(l))-v)>1e-6 for l,v in zip(LINES,p)): flag('distribution_probability_mismatch',key)
            except (KeyError,TypeError,ValueError,IndexError): flag('invalid_distribution',key)
    bank=read(root/'dunya_veri_merkezi/veri_bankasi.json'); coverage={}
    for section in ('gecmis','fikstur','karantina'):
        rows=bank[section]; counts['data_'+section]=len(rows); coverage[section]=dict(Counter(r.get('lig_kodu','UNKNOWN') for r in rows.values() if isinstance(r,dict)))
    return {'version':'MASTER_TEST_V1','read_only':True,'counts':dict(counts),'issues':dict(issues),'examples':dict(examples),'v18_locked':{l:{'n':a[0],'wins':a[1]} for l,a in locked.items()},'v18_probability_metrics':{k:{'n':a[0],'mean_probability':a[1]/a[0],'observed_rate':a[2]/a[0],'brier':a[3]/a[0]} for k,a in metrics.items()},'olympus_engines':dict(engines),'data_coverage':coverage}


"""Read-only DVM coverage report. No engine imports, network or writes."""
import argparse
import json
from collections import Counter, defaultdict
from datetime import datetime, timezone, timedelta
from pathlib import Path
import hashlib


def date(value):
    try:
        if not isinstance(value, str):
            return None, False
        d = datetime.fromisoformat(value.replace('Z', '+00:00'))
        exact = d.tzinfo is not None and len(value) > 10
        return d.astimezone(timezone.utc) if exact else d.replace(tzinfo=timezone.utc), exact
    except (ValueError, OverflowError):
        return None, False


def report(root, now):
    base = root / 'dunya_veri_merkezi'
    raw = (base / 'veri_bankasi.json').read_bytes()
    bank = json.loads(raw)
    catalog = json.loads((base / 'lig_haritasi.json').read_text(encoding='utf-8'))
    leagues = {x['kod']: x for x in catalog['ligler']}
    passive = set(catalog.get('pasif_arsiv_ligleri', []))
    rows = defaultdict(Counter)
    latest = {}
    sources = Counter()
    issues = Counter()
    for section in ('gecmis', 'fikstur'):
        seen = set()
        for record in bank[section].values():
            league = record.get('lig_kodu') or 'UNKNOWN'
            r = rows[league]
            r[section] += 1
            sources[record.get('kaynak') or 'UNKNOWN'] += 1
            d, exact = date(record.get('tarih'))
            if not d:
                issues['invalid_date'] += 1
                continue
            if not exact:
                r['date_without_exact_timezone'] += 1
            key = (league, record.get('ev_sahibi'), record.get('deplasman'), d.isoformat())
            if key in seen:
                issues['duplicate_exact_key'] += 1
            seen.add(key)
            if section == 'gecmis':
                if record.get('durum') != 'FINISHED' or any(type(record.get(k)) is not int or record[k] < 0 for k in ('ev_gol','dep_gol')):
                    issues['invalid_finished_record'] += 1
                    continue
                if d >= now:
                    issues['history_not_before_cutoff'] += 1
                    continue
                latest[league] = max(d, latest.get(league, d))
                for days in (90,180,365,730):
                    if d >= now - timedelta(days=days):
                        r[f'history_{days}d'] += 1
            elif d < now:
                r['past_scheduled'] += 1
            elif exact and record.get('durum') == 'SCHEDULED':
                r['future_exact'] += 1
            else:
                r['future_unverified'] += 1
    out = []
    for league in sorted(set(leagues) | set(rows)):
        r = rows[league]
        out.append(dict(kod=league, lig=leagues.get(league, {}).get('lig'), pasif_arsiv=league in passive, **{k:r[k] for k in ('gecmis','fikstur','history_90d','history_180d','history_365d','history_730d','past_scheduled','future_exact','future_unverified','date_without_exact_timezone')}, latest_history=latest[league].isoformat() if league in latest else None))
    return dict(version='MASTER_DATA_V1', read_only=True, cutoff=now.isoformat(), bank_updated=bank.get('guncelleme'), bank_sha256=hashlib.sha256(raw).hexdigest(), catalog_leagues=len(leagues), bank_connected=bank.get('ana_sistem_baglantisi'), history_total=len(bank['gecmis']), fixture_total=len(bank['fikstur']), quarantine_total=len(bank['karantina']), sources=dict(sources), issues=dict(issues), leagues=out)




def calibration(root):
    groups=defaultdict(lambda: [0,0.,0.,0.,0.])
    excluded=Counter()
    def add(engine,line,p,total,league):
        if not math.isfinite(p) or not 0<=p<=1: raise ValueError('probability')
        y=int(total>float(line)); band=min(9,int(p*10))
        for key in ((engine,line,'ALL',str(band)),(engine,line,league,'ALL')):
            a=groups[key]; a[0]+=1; a[1]+=p; a[2]+=y; a[3]+=(p-y)**2; q=min(1-1e-12,max(1e-12,p)); a[4]-=y*math.log(q)+(1-y)*math.log(1-q)
    for engine,filename in [('V18','v18_tahmin_arsivi.json'),('ASLAN','aslan_tahmin_arsivi.json')]:
        if not (root/filename).exists(): excluded[engine+'_missing_archive']+=1; continue
        seen=set()
        for r in read(root/filename):
            try:
                if r.get('durum')!='DOGRULANDI': continue
                m=r['mac'] if engine=='V18' else r
                total=(r.get('sonuc') or {}).get('toplam_gol') if engine=='V18' else r.get('toplam_gol')
                if type(total) is not int or total<0: raise ValueError('score')
                key=r.get('kimlik') if engine=='V18' else r.get('id')
                if not key or key in seen or timestamp(r['kilit_zamani_utc'])>=timestamp(m['tarih']): raise ValueError('identity/time')
                seen.add(key)
                league=m.get('lig_kodu') or str(key).split('|')[0]
                vals={l:float(r['olasiliklar'][l+'_ust'])/100 for l in LINES} if engine=='V18' else {str(r['gol_cizgisi']):float(r['model_yuzdesi'])/100}
                if any(l not in LINES or not math.isfinite(p) or not 0<=p<=1 for l,p in vals.items()): raise ValueError('probability')
                for l,p in vals.items(): add(engine,l,p,total,league)
            except (KeyError,TypeError,ValueError,AttributeError): excluded[engine+'_invalid']+=1
    rows=[]
    for (engine,line,league,band),a in sorted(groups.items()):
        n=a[0]; rows.append(dict(engine=engine,line=line,league=league,probability_band=band,n=n,mean_probability=a[1]/n,observed_rate=a[2]/n,brier=a[3]/n,log_loss=a[4]/n,gap=a[1]/n-a[2]/n,small_sample=n<30))
    return dict(scope='V18 all archived lines; ASLAN selected line only; descriptive, not out-of-sample validation',excluded=dict(excluded),rows=rows)

def olympus_diagnostics(root):
    groups=defaultdict(Counter); matches=defaultdict(dict)
    for path in sorted((root/'olympus_lab/archive/predictions_parts').glob('*.json')):
        for key,r in read(path).items():
            g=groups[r['engine']]; g['n']+=1
            for w in set(r.get('diagnostics',{}).get('warnings',[])): g['warning:'+str(w)]+=1
            if r.get('match_id') and r.get('score') is not None: matches[r['match_id']][r['engine']]=tuple(r['score'])
    complete=[m for m in matches.values() if len(m)==6]
    return dict(engines={k:dict(v) for k,v in groups.items()},complete_six_engine_matches=len(complete),same_score_matches=sum(len(set(m.values()))==1 for m in complete),scope='descriptive scores only; agreement is not accuracy; no engine changes')

def activation(root):
    """Prequential V18 experiment; never writes or publishes predictions."""
    rows=[]; excluded=Counter(); seen=set()
    def probs(d):
        p=[float(d[l+'_ust'])/100 for l in LINES]
        if any(not math.isfinite(v) or not 0<=v<=1 for v in p) or any(a<b for a,b in zip(p,p[1:])): raise ValueError('probability')
        return p
    for r in read(root/'v18_tahmin_arsivi.json'):
        if r.get('durum')!='DOGRULANDI': continue
        try:
            m=r['mac']; key=r['kimlik']; created=timestamp(m['hesaplama_zamani_utc']); lock=timestamp(r['kilit_zamani_utc']); kick=timestamp(m['tarih']); verified=timestamp(r['sonuc_dogrulama_zamani_utc'])
            if key in seen or not created<=lock<kick<verified: raise ValueError('time or duplicate')
            total=r['sonuc']['toplam_gol']
            if type(total) is not int or total<0: raise ValueError('score')
            base=probs(r['olasiliklar']); alt=probs(m['alternatif_tahmin']); history=m['gol_gecmisi']; frequencies=[]
            for side in ('ev','dep'):
                games=history[side]
                if len(games)<5 or any(len(g)!=2 or any(type(v) is not int or v<0 for v in g) for g in games): raise ValueError('history')
                frequencies.append([sum(sum(g)>float(l) for g in games)/len(games) for l in LINES])
            freq=[(a+b)/2 for a,b in zip(*frequencies)]
            candidates={'base':base,'alternative':alt,'blend_25':[.75*a+.25*b for a,b in zip(base,alt)],'blend_50':[(a+b)/2 for a,b in zip(base,alt)],'frequency_10':[.9*a+.1*b for a,b in zip(base,freq)],'frequency_25':[.75*a+.25*b for a,b in zip(base,freq)]}
            rows.append((created,verified,key,total,candidates)); seen.add(key)
        except (KeyError,TypeError,ValueError,AttributeError,OverflowError): excluded['missing_or_invalid']+=1
    rows.sort(key=lambda r:(r[0],r[2])); metrics=defaultdict(lambda:[0,0.,0.,0.]); chosen=Counter(); warmup=0
    for created,verified,key,total,candidates in rows:
        prior=[r for r in rows if r[1]<created]
        if len(prior)<30: warmup+=1; continue
        # Select one full distribution using previous verified outcomes, preserving monotonicity.
        def loss(name):
            return sum((r[4][name][i]-int(r[3]>float(LINES[i])))**2 for r in prior for i in range(1,6))/(5*len(prior))
        best=min(candidates,key=loss); chosen[best]+=1
        for name,p in {**candidates,'adaptive':candidates[best]}.items():
            for i,l in enumerate(LINES):
                y=int(total>float(l)); v=p[i]; q=max(1e-12,min(1-1e-12,v)); a=metrics[name,l]; a[0]+=1; a[1]+=(v-y)**2; a[2]-=y*math.log(q)+(1-y)*math.log(1-q); a[3]+=y
    return {'scope':'V18 archived pre-match fields only; research, no production changes; history provenance not independently verified','eligible':len(rows),'warmup_excluded':warmup,'evaluated':len(rows)-warmup,'excluded':dict(excluded),'adaptive_choices':dict(chosen),'metrics':[{'model':name,'line':l,'n':a[0],'brier':a[1]/a[0],'log_loss':a[2]/a[0],'events':a[3]} for (name,l),a in sorted(metrics.items())]}

def activation_extended(root, now):
    """Fixed candidate comparisons on matched archived records; no fitting or publication."""
    exclusions=Counter(); cohorts=defaultdict(list); seen=set(); dates=[]
    archive=read(root/'v18_tahmin_arsivi.json')
    ids=Counter(r.get('kimlik') for r in archive)
    def probs(d):
        p=[float(d[l+'_ust'])/100 for l in LINES]
        if any(not math.isfinite(v) or not 0<=v<=1 for v in p) or any(a<b for a,b in zip(p,p[1:])): raise ValueError('probability')
        return p
    for r in archive:
        if r.get('durum')!='DOGRULANDI': continue
        try:
            key=r['kimlik']; m=r['mac']; lock=timestamp(r['kilit_zamani_utc']); kick=timestamp(m['tarih']); verified=timestamp(r['sonuc_dogrulama_zamani_utc']); created=timestamp(m['hesaplama_zamani_utc'])
            if not key or ids[key]!=1 or not created<=lock<kick<verified<=now: raise ValueError('time')
            total=r['sonuc']['toplam_gol']; base=probs(r['olasiliklar'])
            if type(total) is not int or total<0: raise ValueError('score')
        except (KeyError,TypeError,ValueError,AttributeError,OverflowError):
            exclusions['base_identity_time_score_or_probability']+=1; continue
        dates.append((created,verified)); cohorts['base_all'].append((total,{'base':base}))
        try:
            alt=probs(m['alternatif_tahmin'])
        except (KeyError,TypeError,ValueError,AttributeError,OverflowError):
            exclusions['alternative_missing_or_invalid']+=1; alt=None
        if alt is not None:
            cohorts['base_vs_alternative'].append((total,{'base':base,'alternative':alt,'blend_25':[.75*a+.25*b for a,b in zip(base,alt)],'blend_50':[(a+b)/2 for a,b in zip(base,alt)]}))
        try:
            freq=[]
            for side in ('ev','dep'):
                games=m['gol_gecmisi'][side]
                if len(games)<5 or any(len(g)!=2 or any(type(v) is not int or v<0 for v in g) for g in games): raise ValueError('history')
                freq.append([sum(sum(g)>float(l) for g in games)/len(games) for l in LINES])
            f=[(a+b)/2 for a,b in zip(*freq)]
        except (KeyError,TypeError,ValueError,AttributeError,OverflowError):
            exclusions['goal_history_missing_or_invalid']+=1; continue
        cohorts['base_vs_frequency'].append((total,{'base':base,'frequency_10':[.9*a+.1*b for a,b in zip(base,f)],'frequency_25':[.75*a+.25*b for a,b in zip(base,f)]}))
    results={}
    for cohort,rows in cohorts.items():
        metrics=[]
        for i,l in enumerate(LINES):
            ys=[int(t>float(l)) for t,_ in rows]
            for model in rows[0][1]:
                ps=[d[model][i] for _,d in rows]; n=len(ps)
                qs=[max(1e-12,min(1-1e-12,p)) for p in ps]
                b=sum((p-y)**2 for p,y in zip(ps,ys))/n
                loss=-sum(y*math.log(q)+(1-y)*math.log(1-q) for q,y in zip(qs,ys))/n
                base_b=sum((d['base'][i]-y)**2 for (_,d),y in zip(rows,ys))/n
                metrics.append(dict(line=l,model=model,n=n,events=sum(ys),brier=round(b,6),log_loss=round(loss,6),delta_brier=round(b-base_b,6)))
        results[cohort]=dict(n=len(rows),metrics=metrics)
    return dict(scope='Retrospective fixed comparisons, not independent holdout; archive feature provenance not independently verified; no production change',exclusions=dict(exclusions),cohorts=results,earliest_creation=min((d[0] for d in dates),default=now).isoformat(),latest_verification=max((d[1] for d in dates),default=now).isoformat())


def discovery(root, now):
    """Fixed research rankings and expanding-time comparisons; no engine writes."""
    archive=read(root/'v18_tahmin_arsivi.json'); ids=Counter(r.get('kimlik') for r in archive)
    rejected=Counter(); past=[]; future=[]
    def vector(d):
        p=[float(d[l+'_ust'])/100 for l in LINES]
        if any(not math.isfinite(x) or not 0<=x<=1 for x in p) or any(a<b for a,b in zip(p,p[1:])): raise ValueError('probability')
        return p
    for r in archive:
        try:
            m=r['mac']; key=r['kimlik']; created=timestamp(m['hesaplama_zamani_utc']); lock=timestamp(r['kilit_zamani_utc']); kick=timestamp(m['tarih'])
            if not key or ids[key]!=1 or not created<=lock<kick or lock>now: raise ValueError('identity/time')
            base=vector(r['olasiliklar']); models={'base':base}
            try: alt=vector(m['alternatif_tahmin']); models['alternative']=alt; models['blend_25']=[.75*a+.25*b for a,b in zip(base,alt)]
            except (KeyError,TypeError,ValueError,AttributeError,OverflowError): pass
            try:
                f=[]
                for side in ('ev','dep'):
                    games=m['gol_gecmisi'][side]
                    if len(games)<5 or any(len(g)!=2 or any(type(v) is not int or v<0 for v in g) for g in games): raise ValueError('history')
                    f.append([sum(sum(g)>float(l) for g in games)/len(games) for l in LINES])
                models['frequency_25']=[.75*b+.125*(h+a) for b,h,a in zip(base,*f)]
            except (KeyError,TypeError,ValueError,AttributeError,OverflowError): pass
            row=dict(id=key,kick=kick,lock=lock,created=created,models=models,league=m.get('lig_kodu'),match=f"{m.get('ev_sahibi')} - {m.get('deplasman')}",original=r.get('kilitli_secim'))
            if kick>now and r.get('durum')!='DOGRULANDI': future.append(row); continue
            if r.get('durum')!='DOGRULANDI': continue
            verified=timestamp(r['sonuc_dogrulama_zamani_utc']); s=r['sonuc']; h=s['ev_gol']; a=s['dep_gol']; total=s['toplam_gol']
            if not kick<verified<=now or any(type(v) is not int or v<0 for v in (h,a,total)) or h+a!=total: raise ValueError('result')
            row.update(verified=verified,total=total); past.append(row)
        except (KeyError,TypeError,ValueError,AttributeError,OverflowError): rejected['invalid_record']+=1
    # Independent feature cohorts: learn only from outcomes verified before the forecast creation.
    sequential=[]
    for model in ('alternative','blend_25','frequency_25'):
        cohort=sorted((r for r in past if model in r['models']),key=lambda r:(r['lock'],r['id']))
        stats={l:[0,0.,0.,0,0] for l in LINES}; warm=0
        for r in cohort:
            prior=[q for q in cohort if q['verified']<r['created']]
            if len(prior)<30: warm+=1; continue
            # Choose a whole monotone probability vector, not independently inflated lines.
            def loss(name):
                return sum((q['models'][name][i]-int(q['total']>float(l)))**2 for q in prior for i,l in enumerate(LINES[1:],1))
            chosen=model if loss(model)<loss('base') else 'base'
            for i,l in enumerate(LINES):
                y=int(r['total']>float(l)); b=r['models']['base'][i]; v=r['models'][chosen][i]; a=stats[l]
                a[0]+=1; a[1]+=(b-y)**2; a[2]+=(v-y)**2; a[3]+=y; a[4]+=int(chosen==model)
        for l,a in stats.items():
            sequential.append(dict(model=model,line=l,eligible=len(cohort),warmup=warm,n=a[0],events=a[3],base_brier=a[1]/a[0] if a[0] else None,adaptive_brier=a[2]/a[0] if a[0] else None,alternative_used=a[4]))
    # Same match pool, equal daily selection budget, no optimization on evaluation outcomes.
    comparisons=[]
    for model in ('alternative','blend_25','frequency_25'):
        rows=[r for r in past if model in r['models']]; days=defaultdict(list)
        for r in rows: days[r['kick'].astimezone(timezone.utc).date()].append(r)
        for i,l in enumerate(LINES[1:],1):
            for budget in (5,10):
                stats={name:Counter() for name in ('base',model)}
                for day,group in sorted(days.items()):
                    for name in stats:
                        picks=sorted(group,key=lambda r:(-r['models'][name][i],r['id']))[:budget]
                        stats[name]['n']+=len(picks); stats[name]['hits']+=sum(r['total']>float(l) for r in picks)
                comparisons.append(dict(model=model,line=l,daily_budget=budget,cohort=len(rows),days=len(days),events=sum(r['total']>float(l) for r in rows),base=dict(stats['base']),candidate=dict(stats[model])))
    # Future output uses fixed, transparent variants, never claims they are calibrated or promoted.
    candidates=[]
    for i,l in enumerate(LINES[1:],1):
        for model in ('base','alternative','frequency_25'):
            pool=[r for r in future if model in r['models']]
            for r in sorted(pool,key=lambda r:(-r['models'][model][i],r['id']))[:10]:
                candidates.append(dict(id=r['id'],match=r['match'],league=r['league'],kickoff=r['kick'].isoformat(),line=l,model=model,experimental_probability=round(r['models'][model][i]*100,2),original_locked=r['original']))
    return dict(scope='Retrospective daily equal-budget ranking; not a daily published backtest (all archived locks before individual kickoff, not necessarily before day start). Future rows are research-only, not selections; no engine integration. Feature provenance not independently verified.',past=len(past),future=len(future),rejected=dict(rejected),comparisons=comparisons,candidates=candidates,sequential=sequential)


def render_page(result, root, now, output):
    """Write only the explicitly requested standalone HTML page; no engine writes."""
    from html import escape
    def e(x): return escape(str(x if x is not None else '—'), quote=True)
    def table(headers, rows, cls=''):
        return '<div class="scroll"><table class="'+cls+'"><thead><tr>'+''.join('<th>'+e(h)+'</th>' for h in headers)+'</tr></thead><tbody>'+''.join('<tr>'+''.join('<td data-label="'+e(h)+'">'+e(x)+'</td>' for h,x in zip(headers,row))+'</tr>' for row in rows)+'</tbody></table></div>'
    a=result['audit']; d=result['discovery']; counts=a['counts']; fixed=result['fixed_comparison']; act=result['activation']
    def section(id,title,body): return f'<section id="{id}"><h2>{title}</h2>{body}</section>'
    def pct(n,k): return f'%{100*n/k:.1f}' if k else '—'
    labels={'base':'Ana model','alternative':'Alternatif','blend_25':'Birleşim %25','blend_50':'Birleşim %50','frequency_10':'Frekans %10','frequency_25':'Frekans %25'}
    cards=[('V18 sonuçlanan',counts.get('v18_resolved',0)),('OLYMPUS kayıtları',counts.get('olympus',0)),('Geçmiş veri',counts.get('data_gecmis',0)),('Araştırma maç havuzu',d['future']),('Adaptif test',act['evaluated']),('Denetim uyarıları',sum(a['issues'].values()))]
    body='<div class="cards">'+''.join(f'<article><small>{e(k)}</small><strong>{e(v)}</strong></article>' for k,v in cards)+'</div>'
    body+=section('performans','01 / Kilitli gerçek performans', '<p>Yalnızca V18 arşivindeki sonuçlandırılmış kilitli seçimler. Deneysel sonuçlar dahil değildir.</p>'+table(['Çizgi','Doğru','Yanlış','Toplam','Başarı'],[(l+' ÜST',v['wins'],v['n']-v['wins'],v['n'],pct(v['wins'],v['n'])) for l,v in sorted(a['v18_locked'].items())]))
    body+=section('matematik','02 / Matematik laboratuvarı','<p>Aynı örneklemde karşılaştırma. Brier ve Log Loss: düşük daha iyi. Bağımsız ileri test değildir.</p>'+table(['Grup','Çizgi','Matematik','Maç','Brier','Log Loss','Δ Brier'],[(k,r['line'],labels.get(r['model'],r['model']),r['n'],r['brier'],r['log_loss'],r['delta_brier']) for k,g in fixed['cohorts'].items() for r in g['metrics'] if r['line']!='1.5']))
    body+=section('kesif','03 / Gol keşif karşılaştırması','<p>Günlük eşit seçim bütçesiyle geriye dönük sıralama. Yayınlanmış TOP listesi başarısı değildir.</p>'+table(['Çizgi','Matematik','Günlük limit','Ana doğru','Deney doğru','Fark'],[(r['line'],labels.get(r['model'],r['model']),r['daily_budget'],f"{r['base'].get('hits',0)}/{r['base'].get('n',0)}",f"{r['candidate'].get('hits',0)}/{r['candidate'].get('n',0)}",r['candidate'].get('hits',0)-r['base'].get('hits',0)) for r in d['comparisons']]))
    rows=[r for r in d['candidates'] if timestamp(r['kickoff'])>now]
    body+=section('aday','04 / Gelecek maç araştırması','<p>Deneysel sıralama; kilitli tahmin veya öneri değildir. Aynı maç farklı çizgi ve modellerde tekrar edebilir. Başlangıç saati geçen kayıtlar gizlenir.</p><label>Filtre <input id="filter" placeholder="Takım, lig veya çizgi"></label><p id="empty" hidden>Uygun kayıt yok.</p>'+table(['Maç','Lig','Başlangıç UTC','Çizgi','Matematik','Deneysel olasılık','Orijinal seçim'],[(r['match'],r['league'],r['kickoff'],r['line']+' ÜST',labels.get(r['model'],r['model']),f"%{r['experimental_probability']:.2f}",r['original_locked']) for r in rows],'candidates'))
    body+=section('olympus','05 / OLYMPUS veri sağlığı','<p>Salt okunur. Yüzde eşiği veya karar müdahalesi yok.</p>'+table(['Motor','Kayıt','xG eksik','Ev örneklem uyarısı','Dep örneklem uyarısı'],[(k,v.get('n',0),v.get('warning:XG_UNAVAILABLE',0),v.get('warning:LOW_HOME_SAMPLE',0),v.get('warning:LOW_AWAY_SAMPLE',0)) for k,v in result['olympus_diagnostics']['engines'].items()]))
    def num(v): return f"{v:.5f}" if v is not None else '—'
    body+=section('ogrenme','06 / Kronolojik öğrenme','<p>Her destek ayrı örneklemde test edilir. En az 30 önceden doğrulanmış sonuç gerekir. Aynı maçlar farklı gruplarda bulunabilir. Üretim bağlantısı değildir; arşiv özelliklerinin kaynağı bağımsız doğrulanmadı.</p>'+table(['Matematik','Çizgi','Uygun','Isınma','Test','Ana Brier','Adaptif Brier','Destek seçimi'],[(labels.get(r['model'],r['model']),r['line'],r['eligible'],r['warmup'],r['n'],num(r['base_brier']),num(r['adaptive_brier']),r['alternative_used']) for r in d['sequential'] if r['line']!='1.5']))
    body+=section('kapsam','07 / Lig veri kapasitesi','<p>Veri bankasındaki geçmiş kayıt sayısıdır; motorlara aktarılmış veya bağımsız doğrulanmış maç sayısı değildir.</p>'+table(['Lig','90 gün','180 gün','365 gün','730 gün','Son geçmiş kayıt'],[(r['kod'],r['history_90d'],r['history_180d'],r['history_365d'],r['history_730d'],r['latest_history']) for r in result['data_quality']['leagues']]))
    deep=root/'site/derin_veri_ortak.json'; deepmsg='Bu çalıştırmada köprü çıktısı bulunamadı.'
    if deep.is_file():
        try:
            x=read(deep); deepmsg=f"Köprü zamanı: {x.get('updated_at')} | xG kayıtları: {x.get('xg_matches')} | Takım profili: {len(x.get('team_profiles') or [])}. Bu çıktı ana tahminlere bağlanmış sayılmaz."
        except Exception: deepmsg='Köprü çıktısı okunamadı.'
    top=root/'top_elit_arsiv.json'; topmsg='Arşiv bulunamadı.'
    if top.is_file():
        try: topmsg=f"Arşiv yayın sayısı: {len(read(top).get('yayinlar',[]))}. Ağırlık optimizasyonu ve üretim bağlantısı henüz doğrulanmadı."
        except Exception: topmsg='Arşiv okunamadı.'
    body+=section('veri','08 / Entegrasyon durumu',table(['Bileşen','Durum'],[('TOP ELİT',topmsg),('Derin Veri',deepmsg),('MERSİN LAB','Ayrı depo; bağlantı doğrulanmadı.'),('Ana motorlar','Değiştirilmedi; deneysel destek henüz üretimde değil.'),('Adaptif öğrenme',f"{act['evaluated']} değerlendirme / {act['eligible']} uygun kayıt"),('Geçmiş veri kaynağı','Bağımsız doğrulama tamamlanmadı.')]))
    css='''*{box-sizing:border-box}body{margin:0;background:#0c1015;color:#e8edf2;font:15px system-ui,sans-serif}main{max-width:1200px;margin:auto;padding:22px}header{border-bottom:3px solid #c83b42;padding:20px 0}h1{font-size:clamp(28px,5vw,48px);margin:8px 0}small,p{color:#aeb9c5}a{color:#80dfab}nav{display:flex;gap:12px;flex-wrap:wrap;margin:18px 0}nav a{padding:8px 12px;background:#202831;border-radius:6px;text-decoration:none}.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(145px,1fr));gap:12px}article,section{background:#151b22;border:1px solid #303b47;border-radius:12px;padding:16px}article strong{display:block;font-size:28px;color:#7cdda4;margin-top:8px}section{margin:20px 0}h2{font-size:20px;margin:0 0 12px}.scroll{overflow:auto}table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}td,th{text-align:left;padding:10px;border-bottom:1px solid #303b47;white-space:nowrap}th{color:#aeb9c5;font-size:12px}input{background:#0c1015;color:white;border:1px solid #667480;padding:10px;border-radius:6px;max-width:100%}footer{padding:20px 0;color:#aeb9c5}'''
    css += '''main,section,article,.scroll{min-width:0;max-width:100%}.scroll{overflow-x:auto}td,th{white-space:normal;overflow-wrap:anywhere} [hidden]{display:none!important} @media(max-width:650px){main{padding:12px}section{padding:12px}nav{gap:6px}nav a{padding:8px}.cards{grid-template-columns:repeat(2,minmax(0,1fr))}table{display:block}thead{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%)}tbody,tr,td{display:block;width:100%}tr{border:1px solid #303b47;border-radius:8px;margin:8px 0;padding:6px}td{display:grid;grid-template-columns:minmax(0,42%) minmax(0,1fr);gap:8px;padding:6px;font-size:13px}td:before{content:attr(data-label);color:#aeb9c5;font-weight:600}td:last-child{border:0}}'''
    js="""const f=document.getElementById('filter');function update(){let n=0;for(const r of document.querySelectorAll('.candidates tbody tr')){const t=Date.parse(r.cells[2].textContent);r.hidden=!(t>Date.now()&&r.textContent.toLocaleLowerCase('tr').includes(f.value.toLocaleLowerCase('tr')));if(!r.hidden)n++}document.getElementById('empty').hidden=n>0}f.addEventListener('input',update);update();setInterval(update,60000);"""
    html='<!doctype html><html lang="tr"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>MASTER POWER | V18</title><style>'+css+'</style><main><header><a href="index.html">← TIPSTER PRO V18</a><h1>MASTER POWER V7</h1><p>Matematiksel aktivasyon merkezi · Araştırma modu · '+e(now.isoformat())+' UTC veri kesiti</p></header><nav>'+''.join(f'<a href="#{i}">{t}</a>' for i,t in [('performans','Performans'),('matematik','Matematik'),('kesif','Gol keşfi'),('aday','Maç araştırması'),('olympus','OLYMPUS'),('ogrenme','Öğrenme'),('kapsam','Lig verisi'),('veri','Veri')])+'</nav>'+body+'<footer>Kaynak: yerel V18 arşivleri. Bu sayfa motorların tahminlerini değiştirmez. Güncellik son üretim zamanına bağlıdır.</footer></main><script>'+js+'</script></html>'
    if output.name!='master_power.html' or output.is_symlink(): raise ValueError('Output must be master_power.html, not a symlink')
    output.parent.mkdir(parents=True,exist_ok=True)
    import tempfile, os
    with tempfile.NamedTemporaryFile(mode='w',encoding='utf-8',dir=output.parent,delete=False) as tmp:
        tmp.write(html); name=tmp.name
    os.replace(name,output)


if __name__=='__main__':
    parser=argparse.ArgumentParser(); parser.add_argument('--root',type=Path,default=Path(__file__).resolve().parent.parent); parser.add_argument('--as-of'); parser.add_argument('--page',type=Path); args=parser.parse_args()
    now=datetime.now(timezone.utc)
    if args.as_of:
        now,exact=date(args.as_of)
        if not exact: parser.error('--as-of requires timezone')
    result=dict(version='MASTER_POWER_V7',read_only=not bool(args.page),audit=audit(args.root),data_quality=report(args.root,now),calibration=calibration(args.root),olympus_diagnostics=olympus_diagnostics(args.root),activation=activation(args.root),fixed_comparison=activation_extended(args.root,now),discovery=discovery(args.root,now))
    if args.page:
        render_page(result,args.root,now,args.page)
        print("MASTER POWER PAGE CREATED:",args.page)
        raise SystemExit(0)
    print(json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False))
    print("\nMASTER POWER V7 SUMMARY")
    ext=result['fixed_comparison']
    print("FIXED COHORTS:", {k:v['n'] for k,v in ext['cohorts'].items()})
    print("EXCLUSIONS (may overlap):", ext['exclusions'])
    print("ADAPTIVE EVALUATED:", result['activation']['evaluated'])
    for cohort,group in ext['cohorts'].items():
        print(cohort)
        for r in group['metrics']:
            if r['line'] != '1.5': print(r['line'],r['model'], 'n=',r['n'],'events=',r['events'],'Brier=',r['brier'],'delta=',r['delta_brier'])
    d=result['discovery']
    print("DISCOVERY PAST/FUTURE:",d['past'],d['future'])
    for r in d['comparisons']:
        if r['daily_budget']==10: print(r['model'],r['line'],r['base'],r['candidate'])
    print("EXPERIMENTAL FUTURE ROWS:",len(d['candidates']))
    print("RESEARCH ONLY - NO ENGINE CHANGES")
