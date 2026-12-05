"""Read-only audit. No requests, no changes to prediction or result archives."""
import argparse, json
from pathlib import Path
from collections import Counter, defaultdict
from datetime import datetime, timezone, timedelta
from top_elit_motoru import valid_history, prob, LINES, utc, write
from v18_sonuc_takip import kimlik

def audit(records, now):
    ids=Counter(r.get('kimlik') for r in records)
    groups=defaultdict(list); risk=Counter(); grades=defaultdict(Counter); leagues=defaultdict(Counter); issues=[]
    for r in records:
        ident=r.get('kimlik'); m=r.get('mac') or {}; league=m.get('lig_kodu') or 'BILINMIYOR'; t=utc(m.get('tarih'))
        leagues[league]['arsiv']+=1
        if not ident or ids[ident]!=1 or kimlik(m)!=ident:
            issues.append({'id':ident,'neden':'KIMLIK'}); continue
        if r.get('durum')!='DOGRULANDI':
            leagues[league]['bekleyen']+=1
            if t and t+timedelta(hours=3)<now: issues.append({'id':ident,'neden':'GECMIS_BEKLEYEN'})
            continue
        if not valid_history(r) or utc(r['sonuc_dogrulama_zamani_utc'])>now:
            issues.append({'id':ident,'neden':'SONUC_VEYA_ZAMAN'}); continue
        g=r['sonuc']['toplam_gol']; leagues[league]['dogrulanan']+=1
        for l in LINES:
            p=prob(r,l)
            if p is None: p=prob(m,l)
            if p is not None:
                y=int(g>l); groups[(l,'all')].append((p/100,y)); groups[(l,league)].append((p/100,y))
            if r.get('kilitli_secim')=='RISKLI' and g>l: risk[str(l)]+=1
            if r.get('kilitli_secim')==f'{l} UST': grades[str(l)]['dogru' if g>l else 'yanlis']+=1
    def stats(rows):
        n=len(rows); return {'n':n,'model_ort':round(100*sum(p for p,y in rows)/n,3),'gercek_oran':round(100*sum(y for p,y in rows)/n,3),'brier':round(sum((p-y)**2 for p,y in rows)/n,6)}
    return {'not':'Geriye dönük betimsel denetim; yeni model başarısı değildir. Riskli maçların gerçekleşen sonuçları tahmin sayılmaz.', 'arsiv':len(records),'gol_cizgileri':dict(grades),'riskli_gerceklesen':dict(risk),'kalibrasyon':{f'{l}|{league}':stats(rows) for (l,league),rows in groups.items()},'ligler':dict(leagues),'inceleme':issues}

def main():
    p=argparse.ArgumentParser();p.add_argument('--arsiv',default='v18_tahmin_arsivi.json');p.add_argument('--cikti',required=True);p.add_argument('--now');a=p.parse_args()
    if Path(a.cikti).exists(): p.error('Mevcut dosya korunuyor; yeni çıktı yolu kullanın')
    now=utc(a.now) if a.now else datetime.now(timezone.utc)
    if now is None: p.error('Geçersiz zaman')
    data=json.loads(Path(a.arsiv).read_text(encoding='utf-8'));write(a.cikti,audit(data,now))
if __name__=='__main__': main()
