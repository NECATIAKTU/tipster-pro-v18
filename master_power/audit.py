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

if __name__=='__main__':
    parser=argparse.ArgumentParser(); parser.add_argument('--root',type=Path,default=Path(__file__).resolve().parent.parent); args=parser.parse_args()
    print(json.dumps(audit(args.root),ensure_ascii=False,indent=2,allow_nan=False))
