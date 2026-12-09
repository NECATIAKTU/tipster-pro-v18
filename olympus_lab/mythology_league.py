"""OLYMPUS LAB - Mythology League rankings."""

from .config import ENGINES, GOAL_LINES
from .performance import build_performance


def rank_engines(metrics, field, reverse=False):
    rows = []

    for engine in ENGINES:
        value = metrics[engine].get(field)

        if value is None:
            continue

        rows.append({
            "engine": engine,
            "value": value,
            "matches": metrics[engine]["completed"],
        })

    rows.sort(
        key=lambda row: row["value"],
        reverse=reverse,
    )

    previous = None
    rank = 0

    for index, row in enumerate(rows, 1):
        if row["value"] != previous:
            rank = index

        row["rank"] = rank
        previous = row["value"]

    return rows


def champion(rows):
    return [
        row["engine"]
        for row in rows
        if row["rank"] == 1
    ]


def build_mythology_league(
    archive,
    start_date=None,
    end_date=None,
):
    performance = build_performance(
        archive,
        start_date,
        end_date,
    )

    metrics = performance["fair_comparison"]
    common = performance["common_matches"]

    overall = rank_engines(
        metrics, "brier"
    )

    score_league = rank_engines(
        metrics,
        "score_accuracy",
        reverse=True,
    )

    goal_accuracy = rank_engines(
        metrics,
        "mean_goal_error",
    )

    category_leagues = {}

    for line in GOAL_LINES:
        key = str(line)

        category_metrics = {
            engine: {
                "brier": metrics[engine][
                    "categories"
                ][key]["brier"],
                "completed": common,
            }
            for engine in ENGINES
        }

        ranking = rank_engines(
            category_metrics, "brier"
        )

        category_leagues[key] = {
            "ranking": ranking,
            "champions": champion(ranking),
        }

    coverage = {}

    for engine in ENGINES:
        record = performance["engines"][engine]

        coverage[engine] = {
            "predictions": record["predictions"],
            "completed": record["completed"],
            "pending": record["pending"],
        }

    return {
        "name": "MITOLOJI LIGI",
        "start_date": start_date,
        "end_date": end_date,
        "common_matches": common,
        "status": (
            "ACTIVE" if common
            else "WAITING_FOR_RESULTS"
        ),
        "overall_ranking": overall,
        "overall_champions": champion(overall),
        "score_league": score_league,
        "score_champions": champion(score_league),
        "goal_accuracy_league": goal_accuracy,
        "category_leagues": category_leagues,
        "coverage": coverage,
        "performance": performance,
    }
