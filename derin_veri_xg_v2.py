"""Read-only xG source pilot. No prediction or archive mutations."""
import argparse, csv, datetime as dt, io, json, math, pathlib, unicodedata, urllib.request
from collections import defaultdict, Counter
URL='https://raw.githubusercontent.com/ddzyx/xgmind-football-xg-dataset/main/data/european_football_xg_matches.csv'
SOURCE='XG Mind / CC BY 4.0 (as declared by publisher)'
def norm(s):
    return ' '.join(''.join(c for c in unicodedata.normalize('NFKD',s.casefold()) if not unicodedata.combining(c)).split())
def number(s):
    try:
        v=float(s)
        return v if math.isfinite(v) and v>=0 else None
    except (ValueError,TypeError): return None

def parse(raw, cutoff):
    reader=csv.DictReader(io.StringIO(raw))
    required={'match_id','match_date','league','home_team','away_team','home_score','away_score','xg_home','xg_away'}
    if not required.issubset(reader.fieldnames or []): raise ValueError('Unexpected CSV schema: '+str(reader.fieldnames))
    records={}; rejected=Counter(); conflicts=set()
    for row in reader:
        try: day=dt.date.fromisoformat(row['match_date'][:10])
        except (ValueError,TypeError): rejected['invalid_date']+=1; continue
        if day>=cutoff: rejected['cutoff_or_future']+=1; continue
        h,a=number(row['xg_home']),number(row['xg_away'])
        if h is None or a is None: rejected['missing_xg']+=1; continue
        hg,ag=number(row['home_score']),number(row['away_score'])
        if hg is None or ag is None or not hg.is_integer() or not ag.is_integer(): rejected['invalid_score']+=1; continue
        if not all((row['league'],row['home_team'],row['away_team'],row['match_id'])): rejected['missing_identity']+=1; continue
        key=(day.isoformat(),norm(row['league']),norm(row['home_team']),norm(row['away_team']))
        item=dict(date=day.isoformat(),league=row['league'],home=row['home_team'],away=row['away_team'],home_xg=h,away_xg=a,home_goals=int(hg),away_goals=int(ag),source_id=row['match_id'])
        if key in records and records[key]!=item: conflicts.add(key)
        else: records[key]=item
    for key in conflicts: records.pop(key,None)
    rejected['conflicting_matches']=len(conflicts)
    return list(records.values()),dict(rejected)

def profiles(records):
    teams=defaultdict(list)
    for r in records:
        for side,other in [('home','away'),('away','home')]:
            teams[(r['league'],norm(r[side]))].append(dict(date=r['date'],venue=side,xg=r[side+'_xg'],xga=r[other+'_xg'],goals=r[side+'_goals']))
    def summary(rows,n):
        selected=rows[:n]; k=len(selected)
        return dict(n=k,xg=round(sum(r['xg'] for r in selected)/k,3),xga=round(sum(r['xga'] for r in selected)/k,3),finishing_delta=round(sum(r['goals']-r['xg'] for r in selected)/k,3)) if k else None
    return [dict(league=l,team=t,latest_date=(rows:=sorted(rs,key=lambda r:r['date'],reverse=True))[0]['date'],last5=summary(rows,5),last10=summary(rows,10),home10=summary([r for r in rows if r['venue']=='home'],10),away10=summary([r for r in rows if r['venue']=='away'],10)) for (l,t),rs in sorted(teams.items())]

def main():
    p=argparse.ArgumentParser(); p.add_argument('--csv',type=pathlib.Path); p.add_argument('--output',type=pathlib.Path,default=pathlib.Path('xg_v2_pilot_raporu.json')); p.add_argument('--cutoff',type=dt.date.fromisoformat,default=dt.datetime.now(dt.timezone.utc).date()); args=p.parse_args()
    if args.csv: raw=args.csv.read_text(encoding='utf-8-sig')
    else:
        with urllib.request.urlopen(URL,timeout=45) as response:
            data=response.read(20_000_001)
        if len(data)>20_000_000: raise ValueError('Source exceeds size limit')
        raw=data.decode('utf-8-sig')
    records,rejected=parse(raw,args.cutoff)
    if not records: raise ValueError('No valid xG records; integration remains disabled')
    result=dict(version='XG-V2-PILOT',source=SOURCE,source_url=URL,cutoff_exclusive=args.cutoff.isoformat(),valid_matches=len(records),rejected=rejected,league_coverage=dict(Counter(r['league'] for r in records)),latest_match=max(r['date'] for r in records),team_profiles=profiles(records),matches=records,integrated=False,unsupported=['PSxG','xGOT','individual_goalkeeper','injuries','lineups'])
    args.output.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in result.items() if k not in ('matches','team_profiles')},ensure_ascii=False))
if __name__=='__main__': main()
