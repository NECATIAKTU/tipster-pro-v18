"""Prospective shadow ledger; never writes production predictions."""
import argparse, collections, datetime as dt, hashlib, json, pathlib, statistics, urllib.request
import derin_veri_v1 as v1
import derin_veri_xg_v2 as v2
import derin_veri_v3 as v3
P=pathlib.Path
UTC=dt.timezone.utc

def dump(p,obj):
    p.write_text(json.dumps(obj,ensure_ascii=False,sort_keys=True,indent=2,allow_nan=False),encoding='utf-8')

def identity(m):
    return [m.get(k) for k in ('lig_kodu','ev_sahibi','deplasman','tarih')]

def update(records, ledger, rows, observed, now, digest):
    if observed>now: raise ValueError('future observation')
    idx=v3.index(rows); counts=collections.Counter(r.get('kimlik') for r in records)
    added=graded=0; skipped=collections.Counter()
    for r in records:
        ident=r.get('kimlik'); m=r.get('mac',{}); t=v1.date(m.get('tarih'))
        if not ident or counts[ident]!=1 or not t or not all(identity(m)): continue
        if ident in ledger:
            old=ledger[ident]
            if old['identity']!=identity(m): skipped['identity_changed']+=1; continue
            if old.get('result') is None and v1.verified(r) and v1.date(r['sonuc_dogrulama_zamani_utc'])<=now and v1.date(old['locked_at'])<t:
                old['result']={'goals':r['sonuc']['toplam_gol'],'score':r['sonuc']['skor'],'graded_at':now.isoformat()}; graded+=1
            continue
        c=v1.date(m.get('hesaplama_zamani_utc')); k=v1.date(r.get('kilit_zamani_utc'))
        if not c or not k or not c<=k<=now<t or observed>=t: continue
        if r.get('durum')=='DOGRULANDI': continue
        cutoff=now.date(); h=v3.profile(idx,m['lig_kodu'],m['ev_sahibi'],cutoff); a=v3.profile(idx,m['lig_kodu'],m['deplasman'],cutoff)
        if any(not p['last10'] or p['last10']['n']<5 or (cutoff-dt.date.fromisoformat(p['latest'])).days>35 for p in (h,a)):
            skipped['coverage_or_stale']+=1; continue
        lam=(h['last10']['xg']+a['last10']['xga']+a['last10']['xg']+h['last10']['xga'])/2
        pairs={}
        for line in v3.LINES:
            p=v1.number((r.get('olasiliklar') or {}).get(f'{line}_ust'))
            if p is not None and p<=100:
                pairs[str(line)]={'baseline':p/100,'shadow':.75*p/100+.25*v3.tail(lam,line)}
        if not pairs: continue
        ledger[ident]={'identity':identity(m),'locked_at':now.isoformat(),'baseline_created':c.isoformat(),'baseline_locked':k.isoformat(),'source_observed':observed.isoformat(),'source_sha256':digest,'weight':.25,'profiles':[h,a],'probabilities':pairs,'result':None}; added+=1
    return {'added':added,'graded':graded,'skipped':dict(skipped)}

def metrics(ledger, start=None):
    out={}
    for line in v3.LINES:
        q=[(r['probabilities'][str(line)],int(r['result']['goals']>line)) for r in ledger.values() if r.get('result') and str(line) in r['probabilities'] and (start is None or v1.date(r['identity'][3])>=start)]
        out[str(line)]={'n':len(q)}
        for model in ('baseline','shadow'):
            if q:
                threshold=.75 if line==1.5 else .65
                selected=[y for p,y in q if p[model]>=threshold]
                out[str(line)][model]={'brier':statistics.mean((p[model]-y)**2 for p,y in q),'selected':len(selected),'correct':sum(selected),'wrong':len(selected)-sum(selected)}
    return out

def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--bank',type=P,required=True); ap.add_argument('--root',type=P,default=P('.')); a=ap.parse_args()
    bank=a.bank; bank.mkdir(parents=True,exist_ok=True); snapshots=bank/'snapshots'; snapshots.mkdir(exist_ok=True)
    path=bank/'ledger.json'; ledger=v1.read(path) if path.exists() else {}
    with urllib.request.urlopen(v2.URL,timeout=45) as f: b=f.read(20_000_001)
    if len(b)>20_000_000: raise ValueError('source too large')
    observed=dt.datetime.now(UTC); rows,rejected=v2.parse(b.decode('utf-8-sig'),observed.date())
    if not rows: raise ValueError('empty source')
    digest=hashlib.sha256(b).hexdigest(); snap=snapshots/(digest+'.json')
    if not snap.exists(): dump(snap,{'source':v2.SOURCE,'url':v2.URL,'first_observed':observed.isoformat(),'sha256':digest,'matches':rows,'profiles':v2.profiles(rows),'rejected':rejected})
    records=v1.read(a.root/'v18_dogrulanan_sonuclar.json')['kayitlar']; now=dt.datetime.now(UTC)
    changes=update(records,ledger,rows,observed,now,digest); dump(path,ledger)
    report={'integrated':False,'as_of':now.isoformat(),'source_sha256':digest,'xg_matches':len(rows),'latest_xg':max(r['date'] for r in rows),'locked':len(ledger),'pending':sum(r.get('result') is None for r in ledger.values()),**changes,'all':metrics(ledger),'today':metrics(ledger,now.replace(hour=0,minute=0,second=0,microsecond=0)),'last7days':metrics(ledger,now-dt.timedelta(days=7))}
    dump(bank/'report.json',report); print(json.dumps(report,ensure_ascii=False))
if __name__=='__main__': main()
