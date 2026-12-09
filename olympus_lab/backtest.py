"""OLYMPUS LAB - Chronological backtesting."""

from collections import defaultdict
from datetime import datetime, timezone

from .config import ENGINES, GOAL_LINES
from .engine_manager import run_match
from .learning import prediction_loss


def run_backtest(
    history,
    parameters=None,
    min_history=30,
    max_matches=None,
):
    ordered = sorted(
        history,
        key=lambda m: (m["date"], m["id"]),
    )

    leagues = defaultdict(list)
    results = {
        engine: []
        for engine in ENGINES
    }

    errors = []
    skipped = 0
    tested = 0

    for match in ordered:
        league = match["league"]

        past = [
            row for row in leagues[league]
            if row["date"] < match["date"]
        ]

        leagues[league].append(match)

        if len(past) < min_history:
            skipped += 1
            continue

        if (
            max_matches is not None
            and tested >= max_matches
        ):
            break

        tested += 1

        fixture = {
            **match,
            "home_goals": None,
            "away_goals": None,
            "status": "SCHEDULED",
        }

        actual = [
            match["home_goals"],
            match["away_goals"],
        ]

        try:
            output = run_match(
                past,
                fixture,
                parameters=parameters,
            )

            for engine, prediction in (
                output["predictions"].items()
            ):
                record = {
                    "match_id": match["id"],
                    "league": league,
                    "date": match["date"],
                    "engine": engine,
                    "actual_score": actual,
                    "score": list(
                        prediction["score"]
                    ),
                    "probabilities": prediction[
                        "probabilities"
                    ],
                    "out_of_sample": True,
                }

                record["loss"] = prediction_loss(
                    record
                )

                record["score_correct"] = (
                    record["score"] == actual
                )

                results[engine].append(record)

            for engine, error in (
                output["errors"].items()
            ):
                errors.append({
                    "match_id": match["id"],
                    "engine": engine,
                    "error": error,
                })

        except Exception as error:
            errors.append({
                "match_id": match["id"],
                "error": str(error),
            })

    summary = {}

    for engine, records in results.items():
        n = len(records)

        correct = sum(
            r["score_correct"]
            for r in records
        )

        summary[engine] = {
            "matches": n,
            "brier": (
                sum(r["loss"] for r in records) / n
                if n else None
            ),
            "score_correct": correct,
            "score_accuracy": (
                round(100 * correct / n, 2)
                if n else None
            ),
            "coverage": (
                round(100 * n / tested, 2)
                if tested else None
            ),
        }

    common_sets = [
        {
            r["match_id"]
            for r in results[engine]
        }
        for engine in ENGINES
    ]

    common = set.intersection(*common_sets)

    fair_comparison = {}

    for engine in ENGINES:
        rows = [
            r for r in results[engine]
            if r["match_id"] in common
        ]

        fair_comparison[engine] = {
            "matches": len(rows),
            "brier": (
                sum(r["loss"] for r in rows)
                / len(rows)
                if rows else None
            ),
        }

    return {
        "center": "OLYMPUS BACKTEST",
        "generated_at": datetime.now(
            timezone.utc
        ).isoformat(),
        "tested_matches": tested,
        "warmup_skipped": skipped,
        "common_matches": len(common),
        "summary": summary,
        "fair_comparison": fair_comparison,
        "results": results,
        "errors": errors,
    }
