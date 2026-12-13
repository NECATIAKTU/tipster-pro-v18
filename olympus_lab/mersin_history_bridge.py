import json
from datetime import datetime, timezone
from urllib.request import Request, urlopen

from dunya_veri_merkezi.dogrulama import (
    normalize,
    tarih_dogrula,
    mac_anahtari,
    skor_dogrula,
    pasif_arsiv_ligi,
)

URL = (
    "https://raw.githubusercontent.com/"
    "NECATIAKTU/mersin-lab/main/"
    "mersin_kalici_arsiv.json"
)


def merge_mersin_history(history, blocked=None, now=None):
    now = now or datetime.now(timezone.utc)
    blocked = set(blocked or ())
    result = list(history)

    report = {
        "status": "NO_DATA",
        "added": 0,
        "leagues": {},
        "rejected": 0,
    }

    try:
        request = Request(
            URL,
            headers={"User-Agent": "TIPSTER-PRO"}
        )

        with urlopen(request, timeout=30) as response:
            data = json.load(response)

        records = data["maclar"]

        if not isinstance(records, list):
            raise ValueError("Invalid archive")

        existing = {r["id"] for r in history}
        known_leagues = {r["league"] for r in history}
        candidates = {}
        conflicts = set()

        for raw in records:
            if not isinstance(raw, dict):
                continue

            league = str(raw.get("lig") or "").strip().lower()
            home = str(raw.get("ev") or "").strip()
            away = str(raw.get("dep") or "").strip()

            dt = tarih_dogrula(raw.get("tarih"))
            hg = raw.get("ev_gol")
            ag = raw.get("dep_gol")

            if (
                not league
                or league in known_leagues
                or pasif_arsiv_ligi(league)
                or dt is None
                or dt.date() >= now.date()
                or not normalize(home)
                or not normalize(away)
                or normalize(home) == normalize(away)
                or not skor_dogrula(hg)
                or not skor_dogrula(ag)
            ):
                report["rejected"] += 1
                continue

            day = dt.date().isoformat()

            key = mac_anahtari({
                "lig_kodu": league,
                "tarih": day,
                "ev_sahibi": home,
                "deplasman": away,
            })

            if key in existing or key in blocked:
                continue

            row = {
                "id": key,
                "league": league,
                "home": home,
                "away": away,
                "home_key": normalize(home),
                "away_key": normalize(away),
                "date": day,
                "kickoff": dt.isoformat(),
                "date_only": False,
                "home_goals": hg,
                "away_goals": ag,
                "source": "ESPN",
                "season": None,
                "status": "FINISHED",
            }

            if key in candidates:
                if candidates[key] != row:
                    conflicts.add(key)
                continue

            candidates[key] = row

        for key, row in candidates.items():
            if key in conflicts:
                continue

            result.append(row)
            league = row["league"]

            report["leagues"][league] = (
                report["leagues"].get(league, 0) + 1
            )

            report["added"] += 1

        report["status"] = (
            "UPDATED" if report["added"] else "NO_NEW_DATA"
        )

        return result, report

    except Exception as error:
        report["status"] = "ERROR"
        report["error"] = str(error)
        return history, report
