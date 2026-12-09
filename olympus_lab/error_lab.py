"""OLYMPUS LAB - Error analysis laboratory."""

from collections import defaultdict

from .config import ENGINES, GOAL_LINES
from .learning import prediction_loss


def analyze_errors(records):
    total = len(records)

    if not total:
        return {
            "matches": 0,
            "status": "WAITING_FOR_RESULTS",
        }

    categories = {}

    for line in GOAL_LINES:
        key = str(line)

        overestimated = 0
        underestimated = 0
        squared_error = 0.0
        signed_error = 0.0

        for record in records:
            p = float(
                record["probabilities"][key]
            )

            y = int(
                sum(record["actual_score"]) > line
            )

            error = p - y

            squared_error += error ** 2
            signed_error += error

            if error > 0.5:
                overestimated += 1

            elif error < -0.5:
                underestimated += 1

        categories[key] = {
            "matches": total,
            "overestimated": overestimated,
            "underestimated": underestimated,
            "brier": round(
                squared_error / total, 6
            ),
            "bias": round(
                signed_error / total, 6
            ),
        }

    score_errors = {
        "exact": 0,
        "home_error": 0,
        "away_error": 0,
        "total_error": 0,
        "too_many_goals": 0,
        "too_few_goals": 0,
    }

    worst_matches = []

    for record in records:
        ph, pa = record["score"]
        ah, aa = record["actual_score"]

        difference = ph + pa - ah - aa

        score_errors["exact"] += int(
            ph == ah and pa == aa
        )

        score_errors["home_error"] += abs(
            ph - ah
        )

        score_errors["away_error"] += abs(
            pa - aa
        )

        score_errors["total_error"] += abs(
            difference
        )

        if difference > 0:
            score_errors["too_many_goals"] += 1

        elif difference < 0:
            score_errors["too_few_goals"] += 1

        worst_matches.append({
            "match_id": record["match_id"],
            "league": record["league"],
            "date": record["date"],
            "home": record["home"],
            "away": record["away"],
            "predicted_score": record["score"],
            "actual_score": record["actual_score"],
            "goal_difference": difference,
            "loss": round(
                prediction_loss(record), 6
            ),
            "diagnostics": record.get(
                "diagnostics", {}
            ),
        })

    worst_matches.sort(
        key=lambda r: r["loss"],
        reverse=True,
    )

    return {
        "matches": total,
        "status": "ACTIVE",
        "categories": categories,
        "score_errors": score_errors,
        "mean_home_error": round(
            score_errors["home_error"] / total, 4
        ),
        "mean_away_error": round(
            score_errors["away_error"] / total, 4
        ),
        "mean_total_error": round(
            score_errors["total_error"] / total, 4
        ),
        "worst_matches": worst_matches[:20],
    }


def build_error_lab(
    archive,
    start_date=None,
    end_date=None,
):
    groups = defaultdict(list)

    for record in archive.values():
        if record.get("status") != "TAMAMLANDI":
            continue

        if start_date and record["date"] < start_date:
            continue

        if end_date and record["date"] > end_date:
            continue

        groups[record["engine"]].append(record)

    engines = {}

    for engine in ENGINES:
        records = groups[engine]

        leagues = defaultdict(list)

        for record in records:
            leagues[record["league"]].append(
                record
            )

        engines[engine] = {
            "global": analyze_errors(records),
            "leagues": {
                league: analyze_errors(matches)
                for league, matches in leagues.items()
            },
        }

    return {
        "name": "OLYMPUS ERROR LAB",
        "start_date": start_date,
        "end_date": end_date,
        "engines": engines,
    }
