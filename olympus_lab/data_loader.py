"""OLYMPUS LAB - Read-only football data adapter."""

import json
from collections import Counter
from datetime import datetime, date, timezone

from .config import DATA_BANK
from .data_bridge import (
    read_live_fixtures,
    merge_fixtures,
)
from .history_bridge import merge_history
from .mersin_history_bridge import merge_mersin_history
from dunya_veri_merkezi.dogrulama import (
    normalize,
    tarih_dogrula,
    mac_anahtari,
    skor_dogrula,
    pasif_arsiv_ligi,
)


def load_data(path=DATA_BANK, now=None):
    now = now or datetime.now(timezone.utc)

    if now.tzinfo is None:
        raise ValueError("Timezone required")

    now = now.astimezone(timezone.utc)

    with open(path, "r", encoding="utf-8") as f:
        bank = json.load(f)

    for field in ("gecmis", "fikstur", "karantina"):
        if not isinstance(bank.get(field), dict):
            raise ValueError("Invalid data bank: " + field)

    history = []
    fixtures = []
    rejected = Counter()
    leagues = {}
    seen = set()
    blocked = set(bank["karantina"])

    for key in list(blocked):
        entries = bank["karantina"][key]
        if not isinstance(entries, list):
            continue
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            for value in entry.values():
                if isinstance(value, dict):
                    blocked.add(mac_anahtari(value))

    for section in ("gecmis", "fikstur"):
        for key, raw in bank[section].items():

            if not isinstance(raw, dict):
                rejected["INVALID_RECORD"] += 1
                continue

            match_id = mac_anahtari(raw)

            if key in blocked or match_id in blocked:
                rejected["QUARANTINE"] += 1
                continue

            league = str(
                raw.get("lig_kodu") or ""
            ).strip().lower()

            if pasif_arsiv_ligi(league):
                rejected["PASSIVE_LEAGUE"] += 1
                continue

            home = str(raw.get("ev_sahibi") or "").strip()
            away = str(raw.get("deplasman") or "").strip()

            if (
                not league
                or not normalize(home)
                or not normalize(away)
                or normalize(home) == normalize(away)
                or not raw.get("kaynak")
            ):
                rejected["INVALID_MATCH"] += 1
                continue

            historical = section == "gecmis"

            expected = (
                "FINISHED" if historical else "SCHEDULED"
            )

            if str(raw.get("durum", "")).upper() != expected:
                rejected["INVALID_STATUS"] += 1
                continue

            dt = tarih_dogrula(
                raw.get("tarih"),
                sadece_tarih=historical,
            )

            if dt is None:
                rejected["INVALID_DATE"] += 1
                continue

            day = (
                dt.date()
                if isinstance(dt, datetime)
                else dt
            )

            hg = raw.get("ev_gol")
            ag = raw.get("dep_gol")

            if historical:
                if (
                    day >= now.date()
                    or not skor_dogrula(hg)
                    or not skor_dogrula(ag)
                ):
                    rejected["INVALID_HISTORY"] += 1
                    continue
            else:
                if (
                    not isinstance(dt, datetime)
                    or dt <= now
                    or hg is not None
                    or ag is not None
                ):
                    rejected["INVALID_FIXTURE"] += 1
                    continue

            if match_id in seen:
                rejected["DUPLICATE"] += 1
                continue

            seen.add(match_id)

            record = {
                "id": match_id,
                "league": league,
                "home": home,
                "away": away,
                "home_key": normalize(home),
                "away_key": normalize(away),
                "date": day.isoformat(),
                "kickoff": dt.isoformat(),
                "date_only": not isinstance(dt, datetime),
                "home_goals": hg,
                "away_goals": ag,
                "source": raw["kaynak"],
                "season": raw.get("sezon"),
                "status": expected,
            }

            counts = leagues.setdefault(
                league,
                {"history": 0, "fixtures": 0},
            )

            if historical:
                history.append(record)
                counts["history"] += 1
            else:
                fixtures.append(record)
                counts["fixtures"] += 1
    live_rows, bridge_report = read_live_fixtures(
        now=now
    )
    history, history_report = merge_history(
        history,
        fixtures + live_rows,
        blocked=blocked,
        now=now,
    )
    history, mersin_report = merge_mersin_history(
        history,
        blocked=blocked,
        now=now,
    )

    for counts in leagues.values():
        counts["history"] = 0

    for row in history:
        counts = leagues.setdefault(
            row["league"],
            {"history": 0, "fixtures": 0},
        )
        counts["history"] += 1
    fixtures, merge_report = merge_fixtures(
        fixtures,
        live_rows,
        history,
        blocked=blocked,
    )

    for counts in leagues.values():
        counts["fixtures"] = 0

    for row in fixtures:
        counts = leagues.setdefault(
            row["league"],
            {"history": 0, "fixtures": 0},
        )
        counts["fixtures"] += 1
    history.sort(key=lambda m: (m["date"], m["id"]))
    fixtures.sort(key=lambda m: m["kickoff"])

    return {
        "history": history,
        "fixtures": fixtures,
        "health": {
            "history_count": len(history),
            "fixture_count": len(fixtures),
            "league_count": len(leagues),
            "leagues": leagues,
            "rejected": dict(rejected),
            "bank_updated": bank.get("guncelleme"),
            "live_bridge": bridge_report,
            "fixture_merge": merge_report,
            "history_bridge": history_report,
            "mersin_history_bridge": mersin_report,
            "read_only": True,
        },
    }


def history_before(history, fixture):
    return [
        match for match in history
        if match["league"] == fixture["league"]
        and match["date"] < fixture["date"]
    ]


if __name__ == "__main__":
    data = load_data()
    print(json.dumps(
        data["health"],
        ensure_ascii=False,
        indent=2,
    ))
