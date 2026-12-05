#!/usr/bin/env python3
"""Independent V18 ranking pilot. Standard library; never edits V18 records."""
import argparse, json, math, statistics as st
from collections import defaultdict
from datetime import datetime, timezone, timedelta
from pathlib import Path

LINES=(1.5,2.5,3.5,4.5,5.5,6.5)
VERSION='TOP-ELIT-1.1-DENETIM'

def utc(v):
    try:
        d=datetime.fromisoformat(str(v).replace('Z','+00:00'))
        return d.astimezone(timezone.utc) if d.tzinfo else None
    except (ValueError,TypeError): return None

def read(p): return json.loads(Path(p).read_text(encoding='utf-8'))
def write(p,d):
    p=Path(p); p.parent.mkdir(parents=True,exist_ok=True)
    tmp=p.with_suffix(p.suffix+'.tmp'); tmp.write_text(json.dumps(d,ensure_ascii=False,indent=2,allow_nan=False)+'\n',encoding='utf-8'); tmp.replace(p)
def prob(r,l):
    v=(r.get('olasiliklar') or r.get('tahmin') or {}).get(f'{l:.1f}_ust')
    return float(v) if type(v) in (int,float) and math.isfinite(v) and 0<=v<=100 else None

def valid_history(r):
    m=r.get('mac') or {}; t=utc(m.get('tarih')); c=utc(m.get('hesaplama_zamani_utc')); k=utc(r.get('kilit_zamani_utc')); v=utc(r.get('sonuc_dogrulama_zamani_utc')); g=(r.get('sonuc') or {}).get('toplam_gol')
    score=r.get('sonuc') or {}; h=score.get('ev_gol'); a=score.get('dep_gol')
    if not (type(h) is int and type(a) is int and min(h,a)>=0 and g==h+a and score.get('skor')==f'{h}-{a}') or r.get('skor_uyarisi'):
        return False
    return r.get('durum')=='DOGRULANDI' and t and c and k and v and c<=k<t<=v and type(g) is int and g>=0

def calibration(records, cutoff):
    stats=defaultdict(lambda:[0,0,0.0])
    seen=set()
    for r in records:
        if not valid_history(r) or utc(r['sonuc_dogrulama_zamani_utc'])>=cutoff: continue
        m=r['mac']; g=r['sonuc']['toplam_gol']
        ident=r.get('kimlik') or m.get('id')
        if not ident or ident in seen: continue
        seen.add(ident)
        for l in LINES:
            p=prob(r,l)
            if p is None: p=prob(m,l)
            if p is None: continue
            for key in [(l,int(p//10)),(l,int(p//10),m.get('lig_kodu'))]:
                a=stats[key];a[0]+=1;a[1]+=g>l;a[2]+=p/100
    return stats

def corrected(p,l,league,stats):
    n,w,s=stats.get((l,int(p//10)),(0,0,0)); ln,lw,ls=stats.get((l,int(p//10),league),(0,0,0))
    global_delta=(w-s)/(n+30); local_delta=(lw-ls-ln*global_delta)/(ln+50)
    return max(0,min(100,p+100*(global_delta+local_delta))),n,ln

def form(m,l):
    h=m.get('gol_gecmisi'); detail={}; signals=[]; warnings=[]
    if not isinstance(h,dict): h={}
    for side in ('ev','dep'):
        raw=h.get(side)
        if not isinstance(raw,(list,tuple)):
            warnings.append(side+': gol geçmişi yok veya biçimi geçersiz'); continue
        seq=[(a[0],a[1]) for a in raw if isinstance(a,(list,tuple)) and len(a)==2 and all(type(x) is int and 0<=x<=30 for x in a)]
        if len(seq)!=len(raw): warnings.append(side+': geçersiz form kaydı çıkarıldı')
        if not seq: warnings.append(side+': gol geçmişi yok'); continue
        d={}
        for n in (5,10,15):
            a=seq[-n:]; totals=[x+y for x,y in a]
            d[str(n)]={'n':len(a),'attigi':round(st.mean(x for x,y in a),2),'yedigi':round(st.mean(y for x,y in a),2),'ust_frekansi':round(100*st.mean(t>l for t in totals),1),'gol_atamama':round(100*st.mean(x==0 for x,y in a),1),'gol_yememe':round(100*st.mean(y==0 for x,y in a),1),'puan_ort':round(st.mean(3 if x>y else 1 if x==y else 0 for x,y in a),2),'medyan_toplam':st.median(totals),'toplam_gol_std':round(st.pstdev(totals),2),'iki_takim_gol':round(100*st.mean(x>0 and y>0 for x,y in a),1),'golsuz_mac':round(100*st.mean(t==0 for t in totals),1)}
        detail[side]=d
        a=seq[-10:]; w=len(a)/(len(a)+8); signals.append((w,100*st.mean(x+y>l for x,y in a)))
        if len(a)<5: warnings.append(side+': küçük örneklem')
        if st.mean(x==0 for x,y in a)>=.4: warnings.append(side+': sık gol atamama')
        if st.mean(y==0 for x,y in a)>=.4: warnings.append(side+': sık gol yememe')
        if st.mean(x+y for x,y in a)-st.median(x+y for x,y in a)>1: warnings.append(side+': yüksek skor aykırı değer etkisi')
    return detail,signals,warnings

def rank(m,l,stats):
    p=prob(m,l)
    if p is None: return None
    adj,n,ln=corrected(p,l,m.get('lig_kodu'),stats)
    f,s,w=form(m,l)
    # Heuristic ranking score, NOT a probability. Form is correlated with V18; modest weight.
    delta=sum(weight*(value-adj) for weight,value in s)/max(2,len(s))
    score=adj+.18*delta
    if len(f)==2:
        h,a=f['ev']['10'],f['dep']['10']
        attack=(h['attigi']+a['yedigi']+a['attigi']+h['yedigi'])/2
        score+=max(-3,min(3,(attack-(l+.5))*1.5))
    alt=prob({'olasiliklar':m.get('alternatif_tahmin')},l)
    if alt is not None:
        score+=max(-3,min(3,(alt-p)*.15))
        if abs(alt-p)>8: w.append('Alternatif model ayrışması')
    return {'id':m['id'],'lig':m.get('lig',''),'mac':m['ev_sahibi']+' - '+m['deplasman'],'tarih':m['tarih'],'cizgi':l,'model_yuzdesi':p,'kalibrasyon_tahmini':round(adj,2),'elit_puani':round(max(0,min(100,score)),2),'kalibrasyon_n':n,'lig_n':ln,'form':f,'kor_noktalar':w,'eksik_veri':['kaleci','forvet/kadro/sakatlık','puan ihtiyacı/lig tablosu','taktik','dinlenme','xG/şut'],'orijinal_secim':m.get('kilitli_secim'),'hesaplama_zamani_utc':m.get('hesaplama_zamani_utc')}

def ordered(rows): return sorted(rows,key=lambda r:(utc(r['tarih']),r['id']))
def strongest(rows,n): return ordered(sorted(rows,key=lambda r:(-r['elit_puani'],-r['cizgi'],utc(r['tarih']),r['id']))[:n])
def create(panel,records,now):
    stats=calibration(records,now); pool=[]; seen=set()
    for m in panel:
        t=utc(m.get('tarih')); c=utc(m.get('hesaplama_zamani_utc')); k=utc(m.get('kilit_zamani_utc')); key=m.get('id')
        if not key or key in seen or not t or not c or not k or not c<=k<=now<t or not m.get('ev_sahibi') or not m.get('deplasman'): continue
        seen.add(key); rows=[x for l in LINES if (x:=rank(m,l,stats))]; pool.append(rows)
    def choose(eligible,lines,n,high_first=False):
        rows=[]
        for opts in pool:
            c=[r for r in opts if r['cizgi'] in lines and eligible(r)]
            if c:
                # Prefer a higher line only when both original and corrected evidence support it.
                strong=[r for r in c if r['cizgi']>=2.5 and min(r['model_yuzdesi'],r['kalibrasyon_tahmini'])>=65]
                rows.append(max(strong,key=lambda r:r['cizgi']) if strong else max(c,key=lambda r:(r['elit_puani'],r['cizgi'])))
        if high_first:
            return ordered(sorted(rows,key=lambda r:(-(r['cizgi']>=2.5),-r['elit_puani'],-r['cizgi'],utc(r['tarih']),r['id']))[:n])
        return strongest(rows,n)
    today=lambda r: utc(r['tarih']).date()==now.date()
    week=lambda r: utc(r['tarih'])<=now+timedelta(days=7)
    groups={}
    for n in (5,10,20): groups['top'+str(n)]=choose(today if n<20 else week,LINES,n)
    for n,days in ((4,2),(8,3),(12,7),(15,7)):
        groups['hazir'+str(n)]=choose(lambda r:utc(r['tarih'])<=now+timedelta(days=days),LINES[1:],n)
    # Each high-goal line remains discoverable; no invented 7.5 probability.
    for l in LINES[1:]:
        groups['star'+str(l)] = choose(
            lambda r: week(r)
            and r['model_yuzdesi'] >= 65
            and r['kalibrasyon_tahmini'] >= 65,
            (l,), 20
        )
    # Separate research lists; never included in published selections or live tracker.
    shadow={'top'+str(n):[dict(r) for r in choose(today if n<20 else week,LINES,n,True)] for n in (5,10,20)}
    for rows in shadow.values():
        for row in rows:
            row['deney_kilit_utc']=now.isoformat()
    return {'surum':VERSION,'zaman':now.isoformat(),'aday_mac':len(pool),'listeler':groups,'deney_listeleri':shadow}

def list_audit(groups):
    return {k:{'adet':len(rows),'ust_1_5':sum(r['cizgi']==1.5 for r in rows),
               'ust_2_5_ve_uzeri':sum(r['cizgi']>=2.5 for r in rows),
               'iki_takim_formu_var':sum(all(r.get('form',{}).get(side,{}).get('10',{}).get('n',0)>=5 for side in ('ev','dep')) for r in rows),
               'esik_destekli':sum(min(r.get('model_yuzdesi',0),r.get('kalibrasyon_tahmini',0)) >= (75 if r['cizgi']==1.5 else 65) for r in rows)}
            for k,rows in groups.items() if not k.startswith('aslan')}

def shadow_grade(rows,results):
    valid=[]
    for r in rows:
        lock=utc(r.get('deney_kilit_utc')); start=utc(r.get('tarih'))
        if lock and start and lock<start: valid.extend(grade([r],results))
    return valid


def aslan_groups(panel, now, report):
    # Separate ASLAN discovery policy; never uses ELIT ranking or changes V18.
    groups={k:[] for k in ('aslanall','aslantop10','aslantop15','aslanhazir4','aslanhazir8','aslanhazir12','aslanhazir15')}
    made=utc(report.get('olusturulma_utc'))
    if not made or made>now: return groups
    matches={m.get('id'):m for m in panel}; pool=[]; seen=set()
    for a in report.get('maclar',[]):
        key=a.get('id'); m=matches.get(key); t=utc(a.get('tarih'))
        if not m or key in seen or not t or not made<t or not now<t or t!=utc(m.get('tarih')): continue
        c=utc(m.get('hesaplama_zamani_utc')); k=utc(m.get('kilit_zamani_utc'))
        if not c or not k or not c<=k<=now: continue
        candidates=[]
        for r in (a.get('analiz') or {}).get('tum_cizgiler',[]):
            try: l=float(r['cizgi'].split()[0]); v=r['model_yuzdesi']
            except (KeyError,ValueError,TypeError,AttributeError): continue
            if l in LINES[1:] and type(v) in (int,float) and math.isfinite(v) and 50<=v<=100: candidates.append((l,float(v)))
        if not candidates: continue
        l,v=max(candidates); seen.add(key)
        pool.append({'id':key,'lig':m.get('lig',''),'mac':m['ev_sahibi']+' - '+m['deplasman'],'tarih':m['tarih'],'cizgi':l,'model_yuzdesi':v,'kaynak':'ASLAN keşif raporu','rapor_zamani_utc':made.isoformat(),'hesaplama_zamani_utc':m['hesaplama_zamani_utc']})
    groups['aslanall']=ordered([r for r in pool if utc(r['tarih'])<=now+timedelta(days=7)])
    for key,n,days in [('aslantop10',10,1),('aslantop15',15,7),('aslanhazir4',4,2),('aslanhazir8',8,3),('aslanhazir12',12,7),('aslanhazir15',15,7)]:
        eligible=[r for r in pool if (utc(r['tarih']).date()==now.date() if key=='aslantop10' else utc(r['tarih'])<=now+timedelta(days=days))]
        groups[key]=ordered(sorted(eligible,key=lambda r:(-r['model_yuzdesi'],-r['cizgi'],utc(r['tarih']),r['id']))[:n])
    return groups


def grade(rows, results):
    out = []
    for row in rows:
        r = results.get(row['id'], {})
        m = r.get('mac') or {}
        s = r.get('sonuc') or {}
        g = s.get('toplam_gol')
        t = utc(row.get('tarih'))
        actual = utc(m.get('tarih'))
        c = utc(row.get('hesaplama_zamani_utc'))
        same_match = (
            r.get('kimlik') == row['id']
            and m.get('id') == row['id']
            and row.get('lig') == m.get('lig')
            and row.get('mac') ==
            (m.get('ev_sahibi', '') + ' - ' +
             m.get('deplasman', ''))
        )
        verified = bool(
            valid_history(r)
            and same_match
            and t and actual and c
            and c < min(t, actual)
            and t == actual
            and row.get('cizgi') in LINES
        )
        out.append({
            **row,
            'sonuc': (
                'DOGRU' if g > row['cizgi']
                else 'YANLIS'
            ) if verified else 'BEKLIYOR',
            'skor': s.get('skor') if verified else None
        })
    return out


def baseline(records, publications):
    results={r.get('kimlik'):r for r in records}; days={}
    for p in sorted(publications,key=lambda x:x.get('zaman','')):
        t=utc(p.get('zaman'))
        if t: days.setdefault(t.date(),p)
    out={}
    for n in (5,10):
        win=loss=full=complete=0
        for day,p in days.items():
            t=utc(p['zaman']); rows=[]
            for a in p.get('adaylar',[]):
                start=utc(a.get('tarih'))
                if start and start>t and start.date()==day: rows.append(a)
            rows=sorted(rows,key=lambda a:-a['yuzde'])[:n]; grades=[]
            for a in rows:
                r=results.get(a['id'],{}); g=(r.get('sonuc') or {}).get('toplam_gol')
                if valid_history(r) and utc(r.get('mac',{}).get('tarih'))==utc(a['tarih']): grades.append(g>float(a['secim'].split()[0]))
            win+=sum(grades);loss+=len(grades)-sum(grades)
            if len(grades)==n: complete+=1;full+=all(grades)
        out['top'+str(n)]={'dogru':win,'yanlis':loss,'tamamlanan_tam_liste':complete,'tam_isabet':full}
    return out

UI=r'''<script>
(()=>{'use strict';
const labels={top5:'TOP 5 ELİT',top10:'TOP 10 ELİT',top20:'TOP 20 ELİT',hazir4:'4’LÜ · 48 saat',hazir8:'8’Lİ · 72 saat',hazir12:'12’Lİ · 7 gün',hazir15:'15’Lİ · 7 gün',star:'★ YILDIZ PERFORMANS MERKEZİ',aslanall:'ASLAN MODU · TAHMİNLER',aslantop10:'ASLAN TOP 10 · Günlük',aslantop15:'ASLAN TOP 15 · 7 gün',aslanhazir4:'ASLAN 4’LÜ · 48 saat',aslanhazir8:'ASLAN 8’Lİ · 72 saat',aslanhazir12:'ASLAN 12’Lİ · 7 gün',aslanhazir15:'ASLAN 15’Lİ · 7 gün'};
let data,box,body,version,period,from,to,status,line,currentKey,aslanNav,legacy=false;
const el=(tag,txt,cls)=>{const e=document.createElement(tag);if(txt!==undefined)e.textContent=txt;if(cls)e.className=cls;return e};
const day=v=>new Date(v).toISOString().slice(0,10), stamp=v=>new Date(v).toLocaleString('tr-TR',{timeZone:'UTC',day:'2-digit',month:'short',hour:'2-digit',minute:'2-digit'}), keys=()=>currentKey==='star'?(line.value==='all'?['star2.5','star3.5','star4.5','star5.5','star6.5']:[line.value]):[currentKey];
const addOption=(s,v,t)=>{let o=el('option',t);o.value=v;s.append(o)};
function range(){let d=new Date();let a=new Date(Date.UTC(d.getUTCFullYear(),d.getUTCMonth(),d.getUTCDate())),b=new Date(a);if(period.value==='week'){a.setUTCDate(a.getUTCDate()-(a.getUTCDay()+6)%7);b=new Date(a);b.setUTCDate(b.getUTCDate()+6)}else if(period.value==='month'){a.setUTCDate(1);b=new Date(Date.UTC(a.getUTCFullYear(),a.getUTCMonth()+1,0))}else if(period.value==='all'){from.value='';to.value='';return}else if(period.value==='custom')return;from.value=day(a);to.value=day(b)}
function publications(){return (data.yayinlar||[]).filter(p=>currentKey==='star'?(keys().some(k=>(p.listeler?.[k]||[]).some(r=>(!from.value||day(r.tarih)>=from.value)&&(!to.value||day(r.tarih)<=to.value)))):((!from.value||day(p.zaman)>=from.value)&&(!to.value||day(p.zaman)<=to.value))).sort((a,b)=>Date.parse(b.zaman)-Date.parse(a.zaman))}
function refreshVersions(){version.replaceChildren();addOption(version,'all','Dönem toplamı · tekil tahminler');for(const p of publications())addOption(version,p.zaman,stamp(p.zaman)+' UTC · '+day(p.zaman));if(publications().length===1)version.value=publications()[0].zaman;render()}
function collect(pubs){
const map=new Map();
for(const p of [...pubs].reverse())
for(const k of keys())
for(const r of p.listeler[k]||[]){
if(currentKey==='star'&&(!(r.cizgi>=2.5&&r.model_yuzdesi>=65&&r.kalibrasyon_tahmini>=65)|| (from.value&&day(r.tarih)<from.value)||(to.value&&day(r.tarih)>to.value)))continue;
const id=JSON.stringify([r.id,r.cizgi]);
if(!map.has(id))map.set(id,r);
else if(r.sonuc!=='BEKLIYOR')map.set(id,{...map.get(id),sonuc:r.sonuc,skor:r.skor});
}
return [...map.values()].sort((a,b)=>Date.parse(a.tarih)-Date.parse(b.tarih)||a.cizgi-b.cizgi);
}
function render(){body.replaceChildren();if(data.kurtarma_modu)body.append(el('p','Son yeni yayın başarısız; önceki yayınlar korunuyor.','te-muted'));if(currentKey==='star')body.append(el('p','Yıldız tarih aralığı maç tarihine göre (UTC).','te-muted'));if(from.value&&to.value&&from.value>to.value){body.append(el('p','Başlangıç tarihi bitişten sonra olamaz.'));return}const pubs=publications(),chosen=version.value==='all'?pubs:pubs.filter(p=>p.zaman===version.value),rows=collect(chosen);const w=rows.filter(r=>r.sonuc==='DOGRU').length,l=rows.filter(r=>r.sonuc==='YANLIS').length,p=rows.length-w-l;let summary=el('div',undefined,'te-stats');for(const [name,num,cls] of [['Tahmin',rows.length,''],['Doğru',w,'te-win'],['Yanlış',l,'te-loss'],['Bekleyen',p,'te-pending']]){let c=el('div');c.append(el('b',String(num),cls),el('small',name));summary.append(c)}body.append(summary,el('p',`Başarı: ${w+l?(100*w/(w+l)).toFixed(1)+'%':'—'} · ${w+l} sonuçlanan · ${chosen.length} yayın`,'te-muted'));
if(currentKey==='star'){const heading=el('h3','Gol çizgisi performansı');body.append(heading);for(const n of [2.5,3.5,4.5,5.5,6.5]){const rr=rows.filter(r=>r.cizgi===n),ww=rr.filter(r=>r.sonuc==='DOGRU').length,ll=rr.filter(r=>r.sonuc==='YANLIS').length;let c=el('article');c.append(el('strong',n+' ÜST'+(n===6.5?' / 7+ gol':'')),el('p',`${ww} doğru · ${ll} yanlış · ${rr.length-ww-ll} bekleyen · Başarı: ${ww+ll?(100*ww/(ww+ll)).toFixed(1)+'%':'—'}`));body.append(c)}}
let target=['star','aslanall'].includes(currentKey)?null:Number(currentKey.replace(/\D/g,''));if(target){let complete=0,full=0;const seen=new Set();for(const pub of chosen){let rr=pub.listeler[currentKey]||[];let sig=JSON.stringify(rr.map(r=>[r.id,r.cizgi]).sort());if(seen.has(sig))continue;seen.add(sig);if(rr.length===target&&rr.every(r=>['DOGRU','YANLIS'].includes(r.sonuc))){complete++;if(rr.every(r=>r.sonuc==='DOGRU'))full++}}body.append(el('p',`Tam isabet: ${full}/${complete} tamamlanmış tam liste`,'te-muted'))}
const filtered=rows.filter(r=>status.value==='all'||r.sonuc===status.value);if(!filtered.length){body.append(el('p','Bu tarih ve sonuç filtresinde kayıt yok.'));return}const table=el('table',undefined,'te-table'),head=el('thead'),hr=el('tr');for(const h of ['','Maçlar / skor','Seçim','Model'])hr.append(el('th',h));head.append(hr);table.append(head);let tb=el('tbody');for(const r of filtered){let tr=el('tr'),state=el('td'),symbol=el('span',r.sonuc==='DOGRU'?'✓':r.sonuc==='YANLIS'?'×':'◷','te-dot '+(r.sonuc==='DOGRU'?'te-good':r.sonuc==='YANLIS'?'te-bad':'te-wait'));symbol.setAttribute('aria-label',r.sonuc);symbol.title=r.sonuc;state.append(symbol);let match=el('td'),names=r.mac.split(' - '),score=String(r.skor||'').match(/^\s*(\d+)\s*[-:–]\s*(\d+)\s*$/);match.append(el('small',r.lig+' · '+stamp(r.tarih)+' UTC','te-meta'));for(let i=0;i<2;i++){let row=el('div',undefined,'te-team');row.append(el('span',i===0?names[0]:names.slice(1).join(' - ')),el('b',score?score[i+1]:'—'));match.append(row)}if(r.skor&&!score)match.append(el('small','Skor: '+r.skor));let pick=el('td',r.cizgi+' ÜST','te-pick'),model=el('td','%'+r.model_yuzdesi);if(r.elit_puani!=null)model.append(el('small','ELİT '+r.elit_puani));let d=el('details');d.append(el('summary','Analiz'));if(r.kaynak)d.append(el('p',r.kaynak+' · V18 olasılığı; bağımsız seçim, yeni olasılık modeli değil.'));else d.append(el('p','Kalibrasyon örneklem: '+r.kalibrasyon_n+' / lig: '+r.lig_n),el('p','Kör noktalar: '+(r.kor_noktalar||[]).join(', ')),el('p','Eksik: '+(r.eksik_veri||[]).join(', ')),el('p','Form: '+JSON.stringify(r.form)));match.append(d);tr.append(state,match,pick,model);tb.append(tr)}table.append(tb);body.append(table)}
function open(k){currentKey=k;box.querySelector('h2').textContent=labels[k];line.hidden=k!=='star';line.value='all';status.value='all';period.value=['top5','top10','aslantop10'].includes(k)?'day':'week';aslanNav.hidden=!k.startsWith('aslan');range();refreshVersions();if(!box.open)box.showModal();box.scrollTop=0}
async function init(){try{let res=await fetch('./top_elit_panel.json',{cache:'no-store'});if(!res.ok)return;data=await res.json();if(!data.yayinlar?.length)return;let home=document.getElementById('tp-home');if(!home)return;let css=el('style');css.textContent=`#te-dialog{box-sizing:border-box;background:#100d0e;color:#fff;border:1px solid #a52a38;border-radius:12px;width:min(96vw,760px);max-height:90vh;overflow:auto;padding:10px;z-index:99999;font-size:14px;line-height:1.35}#te-dialog h2{font-size:18px;margin:8px 0}#te-dialog article{border:1px solid #76232e;background:#211416;padding:8px;margin:5px 0;border-radius:8px}#te-dialog strong,#te-dialog .te-win{color:#39ed20}#te-dialog .te-loss{color:#ff626a}#te-dialog .te-pending{color:#f4cc57}#te-dialog .te-meta,#te-dialog small,#te-dialog .te-muted{font-size:11px;color:#c7bfc0}#te-dialog .te-name{font-weight:700;font-size:14px;overflow-wrap:anywhere;margin:3px 0}#te-dialog .te-row{display:flex;justify-content:space-between;align-items:center;gap:6px;font-size:12px}#te-dialog details{font-size:11px;margin-top:3px;color:#c7bfc0}#te-dialog details p{overflow-wrap:anywhere}#te-dialog .te-stats{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:4px}#te-dialog .te-stats>div{text-align:center;background:#251517;border-radius:6px;padding:6px 2px}#te-dialog .te-stats b,#te-dialog .te-stats small{display:block}#te-dialog .te-stats b{font-size:19px}#te-dialog .te-controls{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:5px;margin-bottom:8px}#te-dialog button,#te-dialog select,#te-dialog input{box-sizing:border-box;min-width:0;max-width:100%;font-size:12px;padding:6px;margin:0;color:#fff;background:#251517;border:1px solid #76232e;border-radius:5px}#te-dialog label{display:grid;gap:2px;font-size:11px}#te-dialog [hidden]{display:none!important}#te-dialog .te-table{width:100%;table-layout:fixed;border-collapse:collapse;font-size:12px}#te-dialog .te-table th,#te-dialog .te-table td{padding:5px 3px;border-bottom:1px solid #68303a;vertical-align:middle;white-space:normal;overflow-wrap:anywhere}#te-dialog .te-table th:first-child{width:30px}#te-dialog .te-table th:nth-child(3){width:57px}#te-dialog .te-table th:nth-child(4){width:54px}#te-dialog .te-team{display:flex;justify-content:space-between;gap:3px;line-height:1.3}#te-dialog .te-team b{flex:none}#te-dialog .te-dot{display:inline-flex;width:25px;height:25px;align-items:center;justify-content:center;border-radius:50%;color:#fff;font-size:22px;font-weight:900}#te-dialog .te-good{background:#459c00}#te-dialog .te-bad{background:#dc3545}#te-dialog .te-wait{background:#a46b00}#te-dialog .te-pick{color:#39ed20;font-weight:700}#te-dialog .te-table small{display:block;font-size:10px}#te-dialog .te-aslan-nav{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:4px;margin:7px 0}#te-dialog::backdrop{background:#000b}`;document.head.append(css);box=el('dialog');box.id='te-dialog';let close=el('button','← Ana menü');close.onclick=()=>box.close();let old=el('button','Eski V18');old.onclick=()=>{let b=document.querySelector('[data-tp="'+(currentKey.startsWith('aslan')?'aslan':currentKey)+'"]');if(b){box.close();legacy=true;try{b.click()}finally{legacy=false}}};box.append(close,old,el('h2','TOP ELİT'),el('p','ELİT puanı başarı yüzdesi değildir. Tarih filtresi: Yıldız maç tarihi, diğer listeler yayın tarihi (UTC).','te-muted'));let controls=el('div',undefined,'te-controls');const field=(t,n)=>{let l=el('label',t);l.append(n);controls.append(l)};period=el('select');for(const [v,t] of [['day','Günlük'],['week','Haftalık'],['month','Aylık'],['all','Tüm arşiv'],['custom','Özel tarih']])addOption(period,v,t);field('Dönem',period);status=el('select');for(const [v,t] of [['all','Tüm sonuçlar'],['DOGRU','Doğru'],['YANLIS','Yanlış'],['BEKLIYOR','Bekleyen']])addOption(status,v,t);field('Sonuç',status);from=el('input');from.type='date';to=el('input');to.type='date';field('Başlangıç',from);field('Bitiş',to);version=el('select');field('Yayın / sürüm',version);line=el('select');addOption(line,'all','Tüm gol çizgileri');for(const l of [2.5,3.5,4.5,5.5,6.5])addOption(line,'star'+l,l+' ÜST');field('Yıldız çizgisi',line);period.onchange=()=>{range();refreshVersions()};from.onchange=to.onchange=()=>{period.value='custom';refreshVersions()};version.onchange=status.onchange=line.onchange=render;aslanNav=el('div',undefined,'te-aslan-nav');for(const k of Object.keys(labels).filter(k=>k.startsWith('aslan'))){let b=el('button',labels[k]);b.type='button';b.onclick=()=>open(k);aslanNav.append(b)}box.append(aslanNav,controls);body=el('div');box.append(body);document.body.append(box);let menu=el('section');menu.className='tp-group';menu.append(el('h2','HAZIR TAHMİNLER MERKEZİ'));let grid=el('div');grid.className='tp-grid';for(const k of ['hazir4','hazir8','hazir12','hazir15']){let b=el('button',labels[k]);b.type='button';b.className='tp-tile';b.onclick=()=>open(k);grid.append(b)}menu.append(grid);home.append(menu);document.addEventListener('click',e=>{let b=e.target.closest('[data-tp]');let k=b?.dataset.tp;if(!legacy&&['star','top5','top10','top20','aslan'].includes(k)){e.preventDefault();e.stopImmediatePropagation();open(k==='aslan'?'aslanall':k)}},true)}catch(e){console.warn('Elit panel yüklenemedi; V18 devam ediyor',e)}}document.addEventListener('DOMContentLoaded',init);})();
</script>
<style>
#te-dialog {
  width: 98vw !important;
  max-width: 98vw !important;
  overflow-x: hidden !important;
  padding: 6px !important;
}
#te-dialog .te-table {
  width: 100% !important;
  min-width: 0 !important;
  table-layout: fixed !important;
  display: table !important;
}
#te-dialog .te-table th,
#te-dialog .te-table td {
  min-width: 0 !important;
  white-space: normal !important;
  overflow-wrap: anywhere !important;
  font-size: 11px !important;
  padding: 4px 2px !important;
}
#te-dialog .te-table th:first-child {
  width: 28px !important;
}
#te-dialog .te-table th:nth-child(3) {
  width: 55px !important;
}
#te-dialog .te-table th:nth-child(4) {
  width: 48px !important;
}
#te-dialog .te-team span {
  min-width: 0 !important;
  overflow-wrap: anywhere !important;
}
#te-dialog .te-meta,
#te-dialog details,
#te-dialog summary,
#te-dialog .te-table small {
  font-size: 9px !important;
  white-space: normal !important;
}
#te-dialog .te-dot {
  width: 22px !important;
  height: 22px !important;
  font-size: 17px !important;
}
</style>'''

def main():
    p=argparse.ArgumentParser();p.add_argument('--panel',default='panel_tahminler.json');p.add_argument('--results',default='v18_dogrulanan_sonuclar.json');p.add_argument('--archive',default='top_elit_arsiv.json');p.add_argument('--site',default='site');p.add_argument('--now');p.add_argument('--replay',action='store_true');p.add_argument('--archive-only',action='store_true');a=p.parse_args()
    if a.archive_only:
        if a.replay: p.error('--archive-only ve --replay birlikte kullanilamaz')
        records=read(a.results)['kayitlar']; pubs=read(a.archive)['yayinlar']; site=Path(a.site)
        if not pubs: raise ValueError('Yayin arsivi bos')
        resultmap={r.get('kimlik'):r for r in records}
    else:
        now=utc(a.now) if a.now else datetime.now(timezone.utc);records=read(a.results)['kayitlar'];panel=read(a.panel)['tahminler']
        if a.replay:
            # Explicit offline replay only; never used in production.
            from v18_panel_aktar import convert
            panel=convert(read('v18_tahmin_arsivi.json'),now)['tahminler']
        pub=create(panel,records,now);
        try:
            report=read('aslan_modu_rapor.json') if Path('aslan_modu_rapor.json').exists() else {}
            pub['listeler'].update(aslan_groups(panel,now,report))
        except (ValueError,TypeError,KeyError,OSError) as exc:
            print('ASLAN liste üretimi atlandı; ELİT ve V18 korunuyor:',exc)
        path=Path(a.archive);hist=read(path) if path.exists() else {'surum':VERSION,'yayinlar':[]}; pubs=hist['yayinlar'];
        if not pub['aday_mac']: print('Güncel ELİT adayı yok; eski arşiv sonuçları güncelleniyor')
        # Daily TOP5/10 fixed to first nonempty publication of same UTC day.
        for key in ('top5','top10','aslantop10'):
            first=next((x for x in pubs if utc(x['zaman']).date()==now.date() and x['listeler'].get(key)),None)
            if first: pub['listeler'][key]=first['listeler'][key]
        for key in ('top5','top10'):
            first=next((x for x in pubs if utc(x['zaman']).date()==now.date() and x.get('deney_listeleri',{}).get(key)),None)
            if first: pub['deney_listeleri'][key]=first['deney_listeleri'][key]
        pub['liste_denetimi']=list_audit(pub['listeler'])
        if not any(x['zaman']==pub['zaman'] for x in pubs): pubs.append(pub)
        write(path,hist);resultmap={r.get('kimlik'):r for r in records};site=Path(a.site)
    
    ilk_yayin = {}

    def checked(rows, key, yayin, deney=False):
        out_rows = []
        for row in rows:
            t = utc(row.get('tarih'))
            p = utc(yayin)
            c = utc(row.get('hesaplama_zamani_utc'))
            r = resultmap.get(row['id'], {})
            actual = utc((r.get('mac') or {}).get('tarih'))

            if p and key in ('top5', 'top10', 'aslantop10'):
                token = (deney, key, p.date(),
                         json.dumps(row, sort_keys=True))
                p = ilk_yayin.setdefault(token, p)

            if t and actual and c and p and c <= p < min(t, actual):
                out_rows.extend(shadow_grade([row], resultmap)
                                if deney else grade([row], resultmap))
            else:
                out_rows.append({**row, 'sonuc': 'BEKLIYOR', 'skor': None})
        return out_rows

    out = {'surum': VERSION, 'yayinlar': [], 'kurtarma_modu': a.archive_only,
           'eski_top_olcum': baseline(records, read('v18_top_arsivi.json')['yayinlar']) if Path('v18_top_arsivi.json').exists() else {}}

    for x in sorted(pubs, key=lambda v: utc(v['zaman'])):
        y = {**x}
        y['listeler'] = {k: checked(v, k, x['zaman']) for k, v in x['listeler'].items()}
        y['liste_denetimi'] = list_audit(y['listeler'])
        if 'deney_listeleri' in x:
            y['deney_listeleri'] = {k: checked(v, k, x['zaman'], True) for k, v in x['deney_listeleri'].items()}
        out['yayinlar'].append(y)

    write(site/'top_elit_panel.json',out);index=site/'index.html';s=index.read_text(encoding='utf-8');marker='<!-- TOP-ELIT-PILOT -->';
    if marker not in s:
        if '</body>' not in s: raise ValueError('Panel body bulunamadı')
        index.write_text(s.replace('</body>',marker+UI+'\n</body>',1),encoding='utf-8')
    if a.archive_only:
        print('ELIT: onceki yayinlar korundu'); return
    print('ELIT',pub['aday_mac'],{k:len(v) for k,v in pub['listeler'].items()},'Eski TOP:',out['eski_top_olcum'])

if __name__=='__main__': main()
