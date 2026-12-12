"""Read-only source adapter; writes only the independent banko archive."""
import argparse, math
from datetime import datetime, timezone
from pathlib import Path
from collections import defaultdict
from for_you_motoru import collect, utc, read, write, update_results, SYSTEMS, LONDON
from olympus_lab.archive import load_archive
from olympus_lab.config import ENGINES

LINES=(2.5,3.5,4.5,5.5,6.5)

def olympus_rows(records, now):
    pools=defaultdict(list)
    for r in records.values():
        t=utc(r.get('kickoff')); lock=utc(r.get('locked_at')); engine=r.get('engine')
        if engine not in ENGINES or not t or not lock or not lock<=now<t or not r.get('match_id') or not r.get('home') or not r.get('away'): continue
        if r.get('status')!='BEKLIYOR': continue
        for line in LINES:
            p=r.get('probabilities',{}).get(str(line))
            if type(p) not in (int,float) or not math.isfinite(p) or not 0<=p<=1: continue
            pools[engine].append(dict(id=r['match_id'],mac=r['home']+' - '+r['away'],lig=r['league'],tarih=t.isoformat(),cizgi=line,yuzde=p*100,kaynak_kilit=lock.isoformat(),kaynak='OLYMPUS ARSIV'))
    return pools

def select(rows, now):
    today=now.astimezone(LONDON).date(); valid=[]
    for r in rows:
        t=utc(r.get('tarih')); lock=utc(r.get('kaynak_kilit')); p=r.get('yuzde')
        if not t or not lock or not lock<=now<t or t.astimezone(LONDON).date()!=today: continue
        if r.get('cizgi') not in LINES or type(p) not in (int,float) or not math.isfinite(p) or not 65<=p<=100: continue
        valid.append(r)
    if not valid:return None
    return dict(sorted(valid,key=lambda r:(-r['yuzde'],-r['cizgi'],r['tarih'],r['id']))[0],secim_kilit=now.isoformat(),sonuc='BEKLIYOR',skor=None)

def run(site, archive_path):
    now=datetime.now(timezone.utc); day=str(now.astimezone(LONDON).date())
    pools, matches, results, health=collect(site,now)
    if not matches: raise ValueError('Canli panel bos; arsiv degistirilmedi.')
    # Only published source selections, never FOR YOU synthetic expansion.
    for system in ('YILDIZ TAHMIN','FIRSAT TAHMIN','GOL KESIF'):
        pools[system]=[r for r in pools[system] if 'tam havuz' not in r.get('kaynak','')]
    pools[SYSTEMS[0]]=[r for r in pools[SYSTEMS[0]] if str(matches[r['id']].get('kilitli_secim','')).replace('Ü','U').strip().startswith(f"{r['cizgi']:.1f} UST")]
    olympus=load_archive(); op=olympus_rows(olympus,now)
    archive=read(archive_path) if archive_path.exists() else {'yayinlar':[]}
    existing={p['key'] for p in archive['yayinlar']}
    for system in list(SYSTEMS)+list(ENGINES):
        key=day+'|'+system
        if key in existing: continue
        row=select((op if system in ENGINES else pools).get(system,[]),now)
        if row: archive['yayinlar'].append(dict(key=key,sistem=system,tarih=day,kilit=now.isoformat(),rows=[row]))
    update_results({'yayinlar':[p for p in archive['yayinlar'] if p['sistem'] not in ENGINES]},results,now)
    for pub in archive['yayinlar']:
        if pub['sistem'] not in ENGINES: continue
        for row in pub['rows']:
            r=olympus.get(row['id']+'|'+pub['sistem'],{}); score=r.get('actual_score')
            if row['sonuc']!='BEKLIYOR' or r.get('status')!='TAMAMLANDI' or utc(r.get('kickoff'))!=utc(row['tarih']):continue
            settled=utc(r.get('settled_at')); t=utc(row['tarih'])
            if not settled or not t<=settled<=now:continue
            if not isinstance(score,list) or len(score)!=2 or any(type(x)!=int or x<0 for x in score):continue
            row.update(skor=f'{score[0]}-{score[1]}',sonuc='DOGRU' if sum(score)>row['cizgi'] else 'YANLIS',sonuc_kayit=now.isoformat())
    archive['gunler']=sorted(set(archive.get('gunler',[]))|{day})
    archive.update(guncelleme=now.isoformat(),bugun=day,sistemler=list(SYSTEMS)+list(ENGINES),saglik=health)
    write(archive_path,archive); write(Path(site)/'banko_arsivi.json',archive)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--site',default='site');p.add_argument('--archive',default='banko_arsivi.json');a=p.parse_args();run(Path(a.site),Path(a.archive))
