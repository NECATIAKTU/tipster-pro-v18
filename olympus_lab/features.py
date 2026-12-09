"""OLYMPUS LAB - Historical team features."""

import math
from statistics import mean, median, pvariance

from .data_loader import history_before
from .config import GOAL_LINES


def average(values):
    return mean(values) if values else None


def team_records(history, team, venue=None):
    records = []

    for match in history:
        home = match["home_key"] == team
        away = match["away_key"] == team

        if not home and not away:
            continue

        if venue == "home" and not home:
            continue

        if venue == "away" and not away:
            continue

        gf = match["home_goals"] if home else (
            match["away_goals"]
        )

        ga = match["away_goals"] if home else (
            match["home_goals"]
        )

        records.append({
            "date": match["date"],
            "gf": gf,
            "ga": ga,
            "total": gf + ga,
            "points": (
                3 if gf > ga else
                1 if gf == ga else 0
            ),
        })

    return sorted(
        records,
        key=lambda r: r["date"],
        reverse=True,
    )


def summarize(records, limit):
    sample = records[:limit]
    n = len(sample)

    if not n:
        return {"n": 0}

    gf = [r["gf"] for r in sample]
    ga = [r["ga"] for r in sample]
    totals = [r["total"] for r in sample]

    weights = [
        math.exp(-i / 6)
        for i in range(n)
    ]

    weight_sum = sum(weights)

    return {
        "n": n,
        "gf": mean(gf),
        "ga": mean(ga),
        "total": mean(totals),
        "median_total": median(totals),
        "variance_total": pvariance(totals),
        "weighted_gf": sum(
            g * w for g, w in zip(gf, weights)
        ) / weight_sum,
        "weighted_ga": sum(
            g * w for g, w in zip(ga, weights)
        ) / weight_sum,
        "failed_to_score": gf.count(0) / n,
        "clean_sheet": ga.count(0) / n,
        "btts": sum(
            r["gf"] > 0 and r["ga"] > 0
            for r in sample
        ) / n,
        "points": mean(
            r["points"] for r in sample
        ),
        "over": {
            str(line): sum(
                t > line for t in totals
            ) / n
            for line in GOAL_LINES
        },
    }


def league_features(history):
    if not history:
        return {"n": 0}

    hg = [m["home_goals"] for m in history]
    ag = [m["away_goals"] for m in history]

    totals = [
        h + a for h, a in zip(hg, ag)
    ]

    return {
        "n": len(history),
        "home_mean": mean(hg),
        "away_mean": mean(ag),
        "total_mean": mean(totals),
        "total_variance": pvariance(totals),
        "over": {
            str(line): sum(
                t > line for t in totals
            ) / len(totals)
            for line in GOAL_LINES
        },
    }


def build_features(history, fixture):
    past = history_before(history, fixture)

    home = team_records(
        past, fixture["home_key"]
    )

    away = team_records(
        past, fixture["away_key"]
    )

    home_venue = team_records(
        past, fixture["home_key"], "home"
    )

    away_venue = team_records(
        past, fixture["away_key"], "away"
    )

    warnings = []

    if len(home) < 5:
        warnings.append("LOW_HOME_SAMPLE")

    if len(away) < 5:
        warnings.append("LOW_AWAY_SAMPLE")

    if not past:
        warnings.append("NO_LEAGUE_HISTORY")

    return {
        "match_id": fixture["id"],
        "league": league_features(past),
        "home": {
            str(n): summarize(home, n)
            for n in (5, 10, 15)
        },
        "away": {
            str(n): summarize(away, n)
            for n in (5, 10, 15)
        },
        "home_venue": {
            str(n): summarize(home_venue, n)
            for n in (5, 10, 15)
        },
        "away_venue": {
            str(n): summarize(away_venue, n)
            for n in (5, 10, 15)
        },
        "warnings": warnings,
        "external_data": {
            "xg": None,
            "xga": None,
            "goalkeeper": None,
            "injuries": None,
            "striker": None,
            "motivation": None,
        },
    }
