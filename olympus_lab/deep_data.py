"""OLYMPUS LAB - Read-only deep data adapter."""

import json
import math

from collections import defaultdict
from datetime import date, datetime, timezone

from .config import PROJECT_ROOT
from derin_veri_xg_v2 import norm


XG_FILE = PROJECT_ROOT / "xg_v2_pilot_raporu.json"

LEAGUES = {
    "eredivisie": "ned.1",
    "mls": "usa.1",
    "bundesliga": "ger.1",
    "la liga": "esp.1",
    "premier league": "eng.1",
    "serie a": "ita.1",
    "ligue 1": "fra.1",
    "primeira liga": "por.1",
    "championship": "eng.2",
    "j1 league": "jpn.1",
    "uefa europa league": "uefa.europa",
    "uefa champions league": "uefa.champions",
}


def valid_number(value):
    return (
        type(value) in (int, float)
        and math.isfinite(value)
        and value >= 0
    )


def load_deep_data(path=XG_FILE):
    index = defaultdict(list)

    report = {
        "source": str(path.name),
        "status": "NO_DATA",
        "valid_matches": 0,
        "rejected": 0,
        "leagues": [],
    }

    if not path.exists():
        return index, report

    try:
        with path.open(
            "r", encoding="utf-8"
        ) as f:
            data = json.load(f)

        records = data["matches"]

        if not isinstance(records, list):
            raise ValueError("Invalid xG records")

        seen = set()

        for row in records:
            try:
                league = LEAGUES.get(
                    norm(row["league"])
                )

                day = date.fromisoformat(
                    row["date"]
                )

                home = norm(row["home"])
                away = norm(row["away"])

                hxg = row["home_xg"]
                axg = row["away_xg"]

                key = (
                    league, day, home, away
                )

                if (
                    not league
                    or not home
                    or not away
                    or home == away
                    or key in seen
                    or not valid_number(hxg)
                    or not valid_number(axg)
                    or day >= datetime.now(
                        timezone.utc
                    ).date()
                ):
                    report["rejected"] += 1
                    continue

                seen.add(key)

                index[(league, home)].append({
                    "date": day,
                    "venue": "home",
                    "xg": hxg,
                    "xga": axg,
                })

                index[(league, away)].append({
                    "date": day,
                    "venue": "away",
                    "xg": axg,
                    "xga": hxg,
                })

                report["valid_matches"] += 1

            except (
                KeyError,
                TypeError,
                ValueError,
                AttributeError,
            ):
                report["rejected"] += 1

        for rows in index.values():
            rows.sort(
                key=lambda r: r["date"],
                reverse=True,
            )

        report["leagues"] = sorted({
            league for league, team in index
        })

        report["status"] = (
            "AVAILABLE" if index
            else "NO_VALID_DATA"
        )

    except Exception as error:
        report["status"] = "ERROR"
        report["error"] = str(error)
        return defaultdict(list), report

    return index, report


def summarize_xg(rows, cutoff, venue=None):
    eligible = [
        row for row in rows
        if row["date"] < cutoff
        and (
            venue is None
            or row["venue"] == venue
        )
    ][:10]

    n = len(eligible)

    if not n:
        return None

    return {
        "n": n,
        "xg": sum(
            r["xg"] for r in eligible
        ) / n,
        "xga": sum(
            r["xga"] for r in eligible
        ) / n,
        "latest_date": eligible[0][
            "date"
        ].isoformat(),
        "age_days": (
            cutoff - eligible[0]["date"]
        ).days,
    }


def fixture_deep_data(index, fixture, as_of=None):
    league = fixture["league"]

    cutoff = date.fromisoformat(
        fixture["date"]
    )

    as_of = as_of or datetime.now(
        timezone.utc
    ).date()

    cutoff = min(cutoff, as_of)

    home = index.get(
        (league, norm(fixture["home"])),
        [],
    )

    away = index.get(
        (league, norm(fixture["away"])),
        [],
    )

    home_xg = summarize_xg(
        home, cutoff, "home"
    )

    away_xg = summarize_xg(
        away, cutoff, "away"
    )

    return {
        "xg_available": bool(
            home_xg and away_xg
        ),
        "home_xg": home_xg,
        "away_xg": away_xg,
        "home_general": summarize_xg(
            home, cutoff
        ),
        "away_general": summarize_xg(
            away, cutoff
        ),
        "goalkeeper": None,
        "injuries": None,
        "striker": None,
        "motivation": None,
        "source": "XG_V2_PILOT",
        "cutoff_exclusive": cutoff.isoformat(),
    }
