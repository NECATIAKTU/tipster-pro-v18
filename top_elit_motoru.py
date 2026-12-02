#!/usr/bin/env python3
"""Independent V18 ranking pilot. Standard library; never edits V18 records."""
import argparse, json, math, statistics as st
from collections import defaultdict
from datetime import datetime, timezone, timedelta
from pathlib import Path

LINES=(1.5,2.5,3.5,4.5,5.5,6.5)
VERSION='TOP-ELIT-1.0-PILOT'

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
    return r.get('durum')=='DOGRULANDI' and t and c and k and v and c<=k<t<=v and type(g) is int and g>=0

def calibration(records, cutoff):
    stats=defaultdict(lambda:[0,0,0.0])
    for r in records:
        if not valid_history(r) or utc(r['sonuc_dogrulama_zamani_utc'])>=cutoff: continue
        m=r['mac']; g=r['sonuc']['toplam_gol']
        for l in LINES:
            p=prob(r,l)
            if p is None: continue
            for key in [(l,int(p//10)),(l,int(p//10),m.get('lig_kodu'))]:
                a=stats[key];a[0]+=1;a[1]+=g>l;a[2]+=p/100
    return stats

def corrected(p,l,league,stats):
    n,w,s=stats.get((l,int(p//10)),(0,0,0)); ln,lw,ls=stats.get((l,int(p//10),league),(0,0,0))
    global_delta=(w-s)/(n+30); local_delta=(lw-ls-ln*global_delta)/(ln+50)
    return max(0,min(100,p+100*(global_delta+local_delta))),n,ln

def form(m,l):
    h=m.get('gol_gecmisi') or {}; detail={}; signals=[]; warnings=[]
    for side in ('ev','dep'):
        raw=h.get(side) or []; seq=[(a[0],a[1]) for a in raw if isinstance(a,(list,tuple)) and len(a)==2 and all(type(x) is int and 0<=x<=30 for x in a)]
        if not seq: warnings.append(side+': gol geçmişi yok'); continue
        d={}
        for n in (5,10,15):
            a=seq[-n:]; totals=[x+y for x,y in a]
            d[str(n)]={'n':len(a),'attigi':round(st.mean(x for x,y in a),2),'yedigi':round(st.mean(y for x,y in a),2),'ust_frekansi':round(100*st.mean(t>l for t in totals),1),'gol_atamama':round(100*st.mean(x==0 for x,y in a),1),'gol_yememe':round(100*st.mean(y==0 for x,y in a),1),'puan_ort':round(st.mean(3 if x>y else 1 if x==y else 0 for x,y in a),2),'medyan_toplam':st.median(totals)}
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
    def choose(eligible,lines,n):
        rows=[]
        for opts in pool:
            c=[r for r in opts if r['cizgi'] in lines and eligible(r)]
            if c:
                # Prefer a higher line only when both original and corrected evidence support it.
                strong=[r for r in c if r['cizgi']>=2.5 and min(r['model_yuzdesi'],r['kalibrasyon_tahmini'])>=65]
                rows.append(max(strong,key=lambda r:r['cizgi']) if strong else max(c,key=lambda r:(r['elit_puani'],r['cizgi'])))
        return strongest(rows,n)
    today=lambda r: utc(r['tarih']).date()==now.date()
    week=lambda r: utc(r['tarih'])<=now+timedelta(days=7)
    groups={}
    for n in (5,10,20): groups['top'+str(n)]=choose(today if n<20 else week,LINES,n)
    for n,days in ((4,2),(8,3),(12,7),(15,7)):
        groups['hazir'+str(n)]=choose(lambda r:utc(r['tarih'])<=now+timedelta(days=days),LINES[1:],n)
    # Each high-goal line remains discoverable; no invented 7.5 probability.
    for l in LINES[1:]: groups['star'+str(l)]=choose(week,(l,),20)
    return {'surum':VERSION,'zaman':now.isoformat(),'aday_mac':len(pool),'listeler':groups}

def grade(rows, results):
    out=[]
    for row in rows:
        r=results.get(row['id'],{}); g=(r.get('sonuc') or {}).get('toplam_gol'); t=utc(row['tarih']); actual=utc((r.get('mac') or {}).get('tarih'))
        verified=r.get('durum')=='DOGRULANDI' and type(g) is int and t==actual
        out.append({**row,'sonuc':('DOGRU' if g>row['cizgi'] else 'YANLIS') if verified else 'BEKLIYOR','skor':(r.get('sonuc') or {}).get('skor') if verified else None})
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
                if r.get('durum')=='DOGRULANDI' and type(g) is int and utc(r.get('mac',{}).get('tarih'))==utc(a['tarih']): grades.append(g>float(a['secim'].split()[0]))
            win+=sum(grades);loss+=len(grades)-sum(grades)
            if len(grades)==n: complete+=1;full+=all(grades)
        out['top'+str(n)]={'dogru':win,'yanlis':loss,'tamamlanan_tam_liste':complete,'tam_isabet':full}
    return out

UI=r'''<script>
(()=>{'use strict';const labels={top5:'TOP 5 ELİT',top10:'TOP 10 ELİT',top20:'TOP 20 ELİT',hazir4:"4’LÜ · 48 saat",hazir8:"8’Lİ · 72 saat",hazir12:"12’Lİ · 7 gün",hazir15:"15’Lİ · 7 gün"};let data,box,body,menu,select,currentKey,legacy=false;const el=(tag,txt)=>{const e=document.createElement(tag);if(txt!==undefined)e.textContent=txt;return e};
function show(k){body.replaceChildren();let pubs=data.yayinlar||[];let latest=pubs[pubs.length-1];if(!latest){body.append(el('p','Henüz yayın yok.'));return}let ix=Number(select.value);let p=pubs[ix]||latest;let keys=k==='star'?['star2.5','star3.5','star4.5','star5.5','star6.5']:[k];for(let key of keys){let rows=p.listeler[key]||[];let target=key.startsWith('star')?20:Number(key.replace(/[^0-9]/g,''));body.append(el('h3',key.startsWith('star')?'★ '+key.slice(4)+' ÜST · Keşif adayları':labels[key]));let w=rows.filter(x=>x.sonuc==='DOGRU').length,l=rows.filter(x=>x.sonuc==='YANLIS').length;body.append(el('p',`${rows.length}/${target} maç | ${w} doğru | ${l} yanlış | ${rows.length-w-l} bekliyor. ${rows.length===target&&w===target?'Tam isabet':''}`));for(let r of rows){let card=el('article');card.append(el('small',r.lig+' · '+new Date(r.tarih).toLocaleString('tr-TR')),el('h3',r.mac),el('strong',r.cizgi+' ÜST · V18 %'+r.model_yuzdesi+' · Elit puan '+r.elit_puani+'/100'),el('p',r.sonuc+(r.skor?' · '+r.skor:'')),el('p',Math.min(r.model_yuzdesi,r.kalibrasyon_tahmini)<65?'Keşif / düşük destek — güçlü onay değil':'Model desteği ≥65; başarı garantisi değil'));let d=el('details');d.append(el('summary','Analiz ve eksik veriler'),el('p','Kalibrasyon örneklem: '+r.kalibrasyon_n+' / lig: '+r.lig_n),el('p','Kör noktalar: '+(r.kor_noktalar.join(', ')||'Belirgin skor geçmişi uyarısı yok')),el('p','Bilinmiyor: '+r.eksik_veri.join(', ')),el('p','Form: '+JSON.stringify(r.form)));card.append(d);body.append(card)}}}
function open(k){currentKey=k;if(!box.open)box.showModal();show(k);select.onchange=()=>show(k)}
async function init(){try{let res=await fetch('./top_elit_panel.json',{cache:'no-store'});if(!res.ok)return;data=await res.json();if(!data.yayinlar?.length)return;let home=document.getElementById('tp-home');if(!home)return;let css=el('style');css.textContent='#te-dialog{background:#130d0e;color:#fff;border:1px solid #d32f43;border-radius:12px;width:min(92vw,760px);max-height:88vh;overflow:auto;padding:16px;z-index:99999}#te-dialog article{border:1px solid #81232e;background:#251517;padding:12px;margin:10px 0;border-radius:10px}#te-dialog strong{color:#39ed20}#te-dialog button,#te-dialog select{margin:4px;padding:8px}#te-dialog::backdrop{background:#000b}';document.head.append(css);box=el('dialog');box.id='te-dialog';let close=el('button','← Ana menü');close.onclick=()=>box.close();let old=el('button','Eski V18 görünümü');old.onclick=()=>{let b=document.querySelector('[data-tp="'+currentKey+'"]');if(b){box.close();legacy=true;try{b.click()}finally{legacy=false}}};box.append(close,old,el('h2','TOP ELİT · PİLOT'),el('p','Elit puanı başarı yüzdesi değildir. Kadro ve diğer eksik veriler uydurulmaz. Yıldız yüksek gol keşif adaylarıdır; 6.5 ÜST = 7+ gol. V18 kilitli seçimleri değişmez.'));select=el('select');data.yayinlar.forEach((p,i)=>{let o=el('option',p.zaman);o.value=i;select.append(o)});select.value=data.yayinlar.length-1;box.append(select);body=el('div');box.append(body);document.body.append(box);menu=el('section');menu.className='tp-group';menu.append(el('h2','HAZIR TAHMİNLER MERKEZİ'));let grid=el('div');grid.className='tp-grid';for(let key of ['hazir4','hazir8','hazir12','hazir15']){let b=el('button',labels[key]);b.type='button';b.className='tp-tile';b.onclick=()=>open(key);grid.append(b)}menu.append(grid);home.append(menu);document.addEventListener('click',e=>{let b=e.target.closest('[data-tp]');let k=b?.dataset.tp;if(!legacy&&['star','top5','top10','top20'].includes(k)){e.preventDefault();e.stopImmediatePropagation();open(k)}},true)}catch(e){console.warn('Elit pilot yüklenemedi; V18 devam ediyor',e)}}document.addEventListener('DOMContentLoaded',init);})();
</script>'''

def main():
    p=argparse.ArgumentParser();p.add_argument('--panel',default='panel_tahminler.json');p.add_argument('--results',default='v18_dogrulanan_sonuclar.json');p.add_argument('--archive',default='top_elit_arsiv.json');p.add_argument('--site',default='site');p.add_argument('--now');p.add_argument('--replay',action='store_true');a=p.parse_args()
    now=utc(a.now) if a.now else datetime.now(timezone.utc);records=read(a.results)['kayitlar'];panel=read(a.panel)['tahminler']
    if a.replay:
        # Explicit offline replay only; never used in production.
        from v18_panel_aktar import convert
        panel=convert(read('v18_tahmin_arsivi.json'),now)['tahminler']
    pub=create(panel,records,now);path=Path(a.archive);hist=read(path) if path.exists() else {'surum':VERSION,'yayinlar':[]}; pubs=hist['yayinlar'];
    if not pub['aday_mac']: raise ValueError('Elit için güncel aday yok; V18 korunuyor')
    # Daily TOP5/10 fixed to first nonempty publication of same UTC day.
    for key in ('top5','top10'):
        first=next((x for x in pubs if utc(x['zaman']).date()==now.date() and x['listeler'].get(key)),None)
        if first: pub['listeler'][key]=first['listeler'][key]
    if not any(x['zaman']==pub['zaman'] for x in pubs): pubs.append(pub)
    write(path,hist);resultmap={r.get('kimlik'):r for r in records};site=Path(a.site)
    out={'surum':VERSION,'yayinlar':[{**x,'listeler':{k:grade(v,resultmap) for k,v in x['listeler'].items()}} for x in pubs], 'eski_top_olcum':baseline(records,read('v18_top_arsivi.json')['yayinlar']) if Path('v18_top_arsivi.json').exists() else {}}
    write(site/'top_elit_panel.json',out);index=site/'index.html';s=index.read_text(encoding='utf-8');marker='<!-- TOP-ELIT-PILOT -->';
    if marker not in s:
        if '</body>' not in s: raise ValueError('Panel body bulunamadı')
        index.write_text(s.replace('</body>',marker+UI+'\n</body>',1),encoding='utf-8')
    print('ELIT',pub['aday_mac'],{k:len(v) for k,v in pub['listeler'].items()},'Eski TOP:',out['eski_top_olcum'])

if __name__=='__main__': main()
