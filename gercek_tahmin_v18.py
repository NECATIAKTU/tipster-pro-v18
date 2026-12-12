"""V18: 42 ESPN liginde kaynak-dogrulanabilir gol olasiligi uretimi.

Guncel fikstur zorunludur; gecmis mac verisi eksikse tahmin uretilmez.
Mevcut tahminler.json / kayitlar.json dosyalarina dokunmaz.
"""
import argparse
import json
import os
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from fikstur_yeni import LIGLER
import dvm_entegrasyon as dvm
from gol_modeli import mac_analizi, bos_takim, negatif_binom_ust
from tahmin_motoru import otomatik_eslestir, indeks_olustur, tarih_utc
from kalici_veri_bankasi_v2 import BANKA
BASE = 'https://site.api.espn.com/apis/site/v2/sports/soccer/{}/scoreboard'


def get_json(lig, day):
    url = BASE.format(lig) + '?' + urlencode({'dates': day.strftime('%Y%m%d'), 'limit': 500})
    with urlopen(Request(url, headers={'User-Agent':'TIPSTER-PRO-V18/1.0'}), timeout=18) as response:
        return json.load(response)

def banka_verisini_oku():
    path = Path(BANKA)

    if not path.exists():
        return []

    data = json.loads(
        path.read_text(encoding="utf-8")
    )

    if data.get("surum") != "KALICI VERI BANKASI V2":
        raise ValueError("Banka surumu hatali")

    records = data.get("maclar")

    if not isinstance(records, list):
        raise ValueError("Banka verisi gecersiz")

    return records
def banka_lig_kayitlari(records, lig, now, days):
    selected = []
    seen = set()
    cutoff = now - timedelta(days=days)

    for record in records:
        try:
            if record["lig_kodu"] != lig:
                continue

            start = tarih_utc(record["tarih"])

            if start is None:
                continue

            if start < cutoff:
                continue

            if start + timedelta(hours=3) >= now:
                continue

            key = record["id"]

            if not key or key in seen or str(key).startswith(dvm.PREFIX):
                continue

            hg = record["ev_gol"]
            ag = record["dep_gol"]

            if type(hg) is not int or type(ag) is not int:
                continue

            if min(hg, ag) < 0:
                continue

            seen.add(key)
            selected.append(record)

        except (KeyError, TypeError, ValueError):
            continue

    return selected
def _event_stats(events):
    teams = defaultdict(bos_takim)
    valid = 0
    def event_order(e):
        raw = e.get('date')
        dt = tarih_utc(raw)
        if dt is None:
            try: dt = datetime.strptime(str(raw), '%Y-%m-%d').replace(tzinfo=timezone.utc)
            except (ValueError, TypeError): dt = datetime.min.replace(tzinfo=timezone.utc)
        return dt, str(e.get('id',''))
    for event in sorted(events.values(), key=event_order):
        try:
            competitors = event['competitions'][0]['competitors']
            home = next(c for c in competitors if c['homeAway'] == 'home')
            away = next(c for c in competitors if c['homeAway'] == 'away')
            h, a = home['team']['displayName'], away['team']['displayName']
            hg, ag = int(home['score']), int(away['score'])
            if not h or not a or hg < 0 or ag < 0 or h == a:
                continue
        except (KeyError, IndexError, StopIteration, ValueError, TypeError):
            continue
        teams[h]['mac'] += 1; teams[h]['attigi'] += hg; teams[h]['yedigi'] += ag
        teams[a]['mac'] += 1; teams[a]['attigi'] += ag; teams[a]['yedigi'] += hg
        teams[h]['ev_mac'] += 1
        teams[h]['ev_attigi'] += hg
        teams[h]['ev_yedigi'] += ag
        teams[h]['son_maclar'].append((hg, ag))
        teams[a]['dep_mac'] += 1
        teams[a]['dep_attigi'] += ag
        teams[a]['dep_yedigi'] += hg
        teams[a]['son_maclar'].append((ag, hg))
        valid += 1
    return dict(teams), valid


def _power_history(lig, now, events, days=90):
    # Existing DVM source, season, identity and conflict policies remain authoritative.
    if lig not in dvm.DVM_LIGLER or lig == dvm.LIG:
        return None
    bank = dvm.read_bank()
    blocked = set()
    for key, row in bank['gecmis'].items():
        if key in bank['karantina'] and isinstance(row, dict) and row.get('lig_kodu') == lig:
            day = dvm._history_day(row.get('yerel_tarih') or row.get('tarih'))
            if day:
                blocked.add((day, dvm._club_identity(lig, row.get('ev_sahibi')), dvm._club_identity(lig, row.get('deplasman'))))
    rows = []
    for key, row in bank['gecmis'].items():
        if key in bank['karantina']:
            continue
        parsed = dvm._history_row(row, lig, now, 365)
        if not parsed:
            continue
        day, h, a, _, _ = parsed
        if day >= now.date() - timedelta(days=days):
            continue
        hi, ai = dvm._club_identity(lig, h), dvm._club_identity(lig, a)
        if any((day + timedelta(days=off), x, y) in blocked for off in (-1, 0, 1) for x, y in ((hi, ai), (ai, hi))):
            continue
        rows.append(row)
    merged = dict(events)
    audit = dvm.reconcile_history(merged, rows, lig, now, 365)
    if not audit['dvm_eklenen']:
        return None
    teams, _ = _event_stats(merged)
    return {'teams': teams, 'audit': audit}


def _power_candidate(home, away, original_teams, power):
    teams = power.get('teams', {})
    if any(t not in teams or teams[t]['mac'] - original_teams[t]['mac'] < 3 for t in (home, away)):
        return None
    model = mac_analizi(home, away, teams)
    probabilities = {}
    for k in range(1, 7):
        key = f'{k + 0.5:.1f}_ust'
        f = sum(sum(sum(g) > k for g in teams[t]['son_maclar']) / len(teams[t]['son_maclar']) for t in (home, away)) / 2
        probabilities[key] = round(.75 * model[key] + 25 * f, 1)
    return {'surum': 'MASTER_POWER_365_PILOT', 'durum': 'GOLGE_TEST',
            'olasiliklar': probabilities, 'poisson_365': model,
            'ev_mac': teams[home]['mac'], 'dep_mac': teams[away]['mac'],
            'ev_ek_mac': teams[home]['mac'] - original_teams[home]['mac'],
            'dep_ek_mac': teams[away]['mac'] - original_teams[away]['mac']}


def historical_stats(lig, now, days, fetch=get_json, power=None):
    events = {}
    errors = 0
    tarih_reddedilen = 0
    banka_hata = None

    try:
        banka_records = banka_lig_kayitlari(
            banka_verisini_oku(), lig, now, days
        )
    except (OSError, ValueError, TypeError,
            KeyError, AttributeError) as exc:
        banka_records = []
        banka_hata = str(exc)
    for i in range(1, days + 1):
        day = (now - timedelta(days=i)).date()
        try:
            payload = fetch(lig, day)
            if not isinstance(payload.get('events'), list):
                raise ValueError('events listesi eksik')
            for e in payload['events']:
                if not isinstance(e, dict) or not e.get('id') or not e.get('status', {}).get('type', {}).get('completed'):
                    continue
                raw_date = e.get('date')
                # Explicit source dates must be inside the historical window.
                # Missing timestamps retain the requested historical day as provenance.
                if raw_date is None:
                    event_day = day
                    e = {**e, 'date': day.isoformat()}
                else:
                    dt = tarih_utc(raw_date)
                    if dt is not None:
                        if not now - timedelta(days=days) <= dt < now - timedelta(hours=3):
                            tarih_reddedilen += 1; continue
                        event_day = dt.date()
                    else:
                        try:
                            event_day = datetime.strptime(str(raw_date), '%Y-%m-%d').date()
                        except (ValueError, TypeError):
                            tarih_reddedilen += 1; continue
                if not now.date()-timedelta(days=days) <= event_day < now.date():
                    tarih_reddedilen += 1; continue
                # Keep the first occurrence of a repeated ID (latest queried day).
                events.setdefault(str(e['id']), e)
        except (OSError, ValueError, KeyError, TypeError):
            errors += 1
    banka_eslesen = 0
    banka_eslesmeyen = 0

    for record in banka_records:
        key = str(record["id"])
        prefix = f"{lig}|"

        if key.startswith(prefix):
            key = key[len(prefix):]

        if key not in events:
            banka_eslesmeyen += 1
            continue

        try:
            competitors = events[key]["competitions"][0]["competitors"]

            home = next(
                c for c in competitors
                if c["homeAway"] == "home"
            )
            away = next(
                c for c in competitors
                if c["homeAway"] == "away"
            )

            if (
                int(home["score"]) == record["ev_gol"]
                and int(away["score"]) == record["dep_gol"]
            ):
                banka_eslesen += 1
            else:
                banka_eslesmeyen += 1

        except (KeyError, TypeError, ValueError,
                IndexError, StopIteration):
            banka_eslesmeyen += 1
    banka_eklenen = 0

    for record in banka_records:
        key = str(record["id"])
        prefix = f"{lig}|"

        if not key.startswith(prefix):
            continue

        key = key[len(prefix):]

        if not key or key in events:
            continue

        h = record.get("ev_sahibi")
        a = record.get("deplasman")

        if not h or not a or h == a:
            continue

        events[key] = {
            "id": key,
            "date": record["tarih"],
            "competitions": [{
                "competitors": [
                    {
                        "homeAway": "home",
                        "team": {"displayName": h},
                        "score": str(record["ev_gol"])
                    },
                    {
                        "homeAway": "away",
                        "team": {"displayName": a},
                        "score": str(record["dep_gol"])
                    }
                ]
            }]
        }

        banka_eklenen += 1      
    dvm_audit = dvm.shared_history(lig, now, days, events)
    teams, valid = _event_stats(events)
    if power is not None and days in (90, 150):
        try:
            extended = _power_history(lig, now, events, days)
            if extended is not None:
                power.update(extended)
        except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError):
            pass  # Optional support never interrupts the original model.
    return dict(teams), {
        "tamamlanmis_mac": valid,
        "hata_gunu": errors,
        "tarih_reddedilen": tarih_reddedilen,
        "sorgu_gunu": days,
        "banka_eslesen": banka_eslesen,
        "banka_eslesmeyen": banka_eslesmeyen,
        "banka_toplam": len(banka_records),
        "banka_hata": banka_hata,
        "banka_eklenen": banka_eklenen,
        **dvm_audit
    }


def produce(fixture, now, days=90, fetch=get_json):
    created = tarih_utc(fixture.get('olusturulma_utc'))
    if created is None or created > now + timedelta(minutes=5) or now - created > timedelta(hours=24):
        raise ValueError('FIKSTUR_GUNCEL_DEGIL: fikstur_yeni.py ile yeniden olusturun')
    matches = fixture.get('maclar')
    if not isinstance(matches, list):
        raise ValueError('Gecersiz maclar listesi')
    by_league = defaultdict(list)
    status = Counter()
    for match in matches:
        if not isinstance(match, dict):
            status['GECERSIZ_MAC'] += 1; continue
        kickoff = tarih_utc(match.get('tarih'))
        if kickoff is None or kickoff <= now:
            status['BASLAMIS_VEYA_TARIHSIZ'] += 1; continue
        league = match.get('lig_kodu')
        if league not in LIGLER and not (league == dvm.LIG and match.get('kaynak') == 'OpenLigaDB' and str(match.get('id','')).startswith(dvm.PREFIX) and os.environ.get('DVM_SNAPSHOT')):
            status['LIG_BILINMIYOR'] += 1; continue
        by_league[league].append(match)
    predictions = []
    audit = {}
    for league, fixtures in sorted(by_league.items()):
        is_dvm = league == dvm.LIG and league not in LIGLER
        label = dvm.AD if is_dvm else LIGLER[league]
        power = {}
        if is_dvm:
            try:
                teams, provenance = dvm.history(now, days)
            except (OSError, ValueError, KeyError, TypeError) as exc:
                status['DVM_VERI_EKSIK'] += len(fixtures)
                audit[league] = {'lig': label, 'durum': 'DVM_VERI_EKSIK', 'hata': str(exc)}
                continue
        else:
            teams, provenance = historical_stats(league, now, days, fetch, power=power)
        audit[league] = {'lig': label, **provenance, 'takim_sayisi': len(teams)}
        # Partial source failures cannot be silently treated as complete history.
        if provenance['hata_gunu'] > max(2, days // 10) or provenance['tamamlanmis_mac'] < 10:
            status['GECMIS_VERI_EKSIK'] += len(fixtures)
            audit[league]['durum'] = 'YETERSIZ_VERI'; continue
        index = indeks_olustur(teams)
        for match in fixtures:
            home = otomatik_eslestir(match.get('ev_sahibi'), teams, index)
            away = otomatik_eslestir(match.get('deplasman'), teams, index)
            if not home or not away or home == away:
                status['TAKIM_ESLESMEDI'] += 1; continue
            if min(teams[home]['mac'], teams[away]['mac']) < 5:
                status['YETERSIZ_TAKIM_GECMISI'] += 1; continue
            try:
                result = mac_analizi(home, away, teams)
            except (ValueError, ArithmeticError, KeyError, TypeError, ZeroDivisionError):
                status['MODEL_HATASI'] += 1; continue
            goller = [
                sum(m)
                for takim in (home, away)
                for m in teams[takim]['son_maclar']
            ]
            alternatif = None
            if len(goller) >= 10:
                ort = sum(goller) / len(goller)
                varyans = sum(
                    (g - ort) ** 2 for g in goller
                ) / (len(goller) - 1)
                lam = result['beklenen_gol']
                alternatif = {
                    f"{k + 0.5:.1f}_ust": round(
                        100 * negatif_binom_ust(lam, varyans, k), 1
                    )
                    for k in range(1, 7)
                }
            predictions.append({
                'id': match.get('id'), 'tarih': match['tarih'], 'lig_kodu': league,
                'lig': label, 'ev_sahibi': match['ev_sahibi'],
                'deplasman': match['deplasman'], 'istatistik_ev': home,
                'istatistik_deplasman': away, 'tahmin': result,
                'hesaplama_zamani_utc': now.isoformat(),
                'veri_kaynagi': (
                    'OpenLigaDB / DVM' if is_dvm else
                    'ESPN + DVM' if provenance.get('dvm_eklenen', 0) > 0 else
                    'ESPN + Kalici Veri Bankasi V2'
                    if provenance['banka_eklenen'] > 0
                    else 'ESPN tamamlanmis mac skorlari'
                ),
                'banka_eklenen': provenance['banka_eklenen'],
                'dvm_eklenen': provenance.get('dvm_eklenen', 0),
                'gecmis_gun': days, 'kaynak_mac_sayisi': provenance['tamamlanmis_mac'],
                'gol_gecmisi': {
                'ev': teams[home]['son_maclar'],
                'dep': teams[away]['son_maclar'],
                },
                'form_veri_denetimi': {
                    'ev_mac_sayisi': len(teams[home]['son_maclar']),
                    'dep_mac_sayisi': len(teams[away]['son_maclar']),
                    'kesim_utc': now.isoformat(),
                    'durum': 'YETERLI_10' if min(len(teams[home]['son_maclar']), len(teams[away]['son_maclar'])) >= 10 else 'SINIRLI_ORNEKLEM',
                },
                'alternatif_tahmin': alternatif,
            })
            try:
                candidate = _power_candidate(home, away, teams, power)
                if candidate:
                    predictions[-1]['master_power_365'] = candidate
                    status['MASTER_POWER_365_ADAY'] += 1
            except (ValueError, ArithmeticError, KeyError, TypeError):
                pass
            status['TAHMIN_URETILDI'] += 1
    return {'olusturulma_utc': now.isoformat(), 'model': 'TIPSTER PRO V18',
            'not': 'Model olasiliklari kalibre edilmis basari oranlari degildir.',
            'tahminler': predictions, 'durum_sayilari': dict(status), 'lig_denetimi': audit}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--fikstur', default='gelecek_maclar.json')
    parser.add_argument('--cikti', default='v18_yeni_tahminler.json')
    parser.add_argument('--gecmis-gun', type=int, default=90)
    args = parser.parse_args()
    if not 30 <= args.gecmis_gun <= 180:
        parser.error('--gecmis-gun 30..180 olmali')
    fixture = json.loads(Path(args.fikstur).read_text(encoding='utf-8'))
    result = produce(fixture, datetime.now(timezone.utc), args.gecmis_gun)
    output = Path(args.cikti)
    if output.exists():
        raise FileExistsError(f'Eski cikti korunuyor: {output}; yeni dosya adi kullanin')
    temp = output.with_suffix(output.suffix + '.tmp')
    temp.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    os.replace(temp, output)
    print('URETILEN:', len(result['tahminler']), 'DURUM:', result['durum_sayilari'])

if __name__ == '__main__':
    main()
