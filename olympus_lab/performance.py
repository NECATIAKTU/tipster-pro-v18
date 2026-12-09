"""OLYMPUS LAB - Engine performance analytics."""

import math

from .config import ENGINES, GOAL_LINES
from .learning import prediction_loss


def percentage(correct, total):
    if not total:
        return None

    return round(
        100 * correct / total, 2
    )


def calculate_metrics(records):
    completed = [
        r for r in records
        if r.get("status") == "TAMAMLANDI"
    ]

    total = len(completed)

    score_correct = sum(
        r["score"] == r["actual_score"]
        for r in completed
    )

    goal_error = sum(
        abs(
            sum(r["score"])
            - sum(r["actual_score"])
        )
        for r in completed
    )

    losses = [
        prediction_loss(r)
        for r in completed
    ]

    categories = {}

    for line in GOAL_LINES:
        key = str(line)

        outcomes = [
            int(sum(r["actual_score"]) > line)
            for r in completed
        ]

        probabilities = [
            float(r["probabilities"][key])
            for r in completed
        ]

        brier = math.fsum(
            (p - y) ** 2
            for p, y in zip(
                probabilities, outcomes
            )
        )

        categories[key] = {
            "matches": total,
            "over_count": sum(outcomes),
            "under_count": total - sum(outcomes),
            "over_frequency": percentage(
                sum(outcomes), total
            ),
            "brier": (
                round(brier / total, 6)
                if total else None
            ),
            "mean_probability": (
                round(
                    math.fsum(probabilities)
                    / total, 6
                )
                if total else None
            ),
        }

    return {
        "predictions": len(records),
        "completed": total,
        "pending": len(records) - total,
        "score_correct": score_correct,
        "score_wrong": total - score_correct,
        "score_accuracy": percentage(
            score_correct, total
        ),
        "mean_goal_error": (
            round(goal_error / total, 4)
            if total else None
        ),
        "brier": (
            round(
                math.fsum(losses) / total, 6
            )
            if total else None
        ),
        "categories": categories,
    }


def build_performance(
    archive,
    start_date=None,
    end_date=None,
):
    records = [
        r for r in archive.values()
        if (
            not start_date
            or r["date"] >= start_date
        )
        and (
            not end_date
            or r["date"] <= end_date
        )
    ]

    groups = {
        engine: [
            r for r in records
            if r["engine"] == engine
        ]
        for engine in ENGINES
    }

    completed_ids = [
        {
            r["match_id"]
            for r in groups[engine]
            if r["status"] == "TAMAMLANDI"
        }
        for engine in ENGINES
    ]

    common_ids = (
        set.intersection(*completed_ids)
        if completed_ids else set()
    )

    performance = {}
    comparison = {}

    for engine in ENGINES:
        performance[engine] = calculate_metrics(
            groups[engine]
        )

        comparison[engine] = calculate_metrics([
            r for r in groups[engine]
            if r["match_id"] in common_ids
            and r["status"] == "TAMAMLANDI"
        ])

    return {
        "start_date": start_date,
        "end_date": end_date,
        "engines": performance,
        "fair_comparison": comparison,
        "common_matches": len(common_ids),
    }
