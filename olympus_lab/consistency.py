"""OLYMPUS LAB - Mathematical consistency league."""

from collections import Counter

from .config import ENGINES, GOAL_LINES
from .health import check_prediction


def build_consistency(archive):
    engines = {}

    for engine in ENGINES:
        checked = 0
        valid = 0
        invalid = 0
        errors = []
        score_distribution = Counter()
        expected_goals = []

        for record in archive.values():
            if record["engine"] != engine:
                continue

            checked += 1

            try:
                distribution = {
                    (h, a): p
                    for h, a, p in record["distribution"]
                }

                prediction = {
                    "distribution": distribution,
                    "probabilities": record["probabilities"],
                    "score": tuple(record["score"]),
                }

                if not check_prediction(prediction):
                    raise ValueError(
                        "Mathematical inconsistency"
                    )

                valid += 1

                score = record["score"]
                score_distribution[sum(score)] += 1

                expected_goals.append(
                    record["expected_goals"]["total"]
                )

            except Exception as error:
                invalid += 1

                errors.append({
                    "match_id": record["match_id"],
                    "error": str(error),
                })

        engines[engine] = {
            "checked": checked,
            "valid": valid,
            "invalid": invalid,
            "consistency_rate": (
                round(100 * valid / checked, 2)
                if checked else None
            ),
            "score_goal_distribution": dict(
                score_distribution
            ),
            "average_expected_goals": (
                round(
                    sum(expected_goals)
                    / len(expected_goals), 4
                )
                if expected_goals else None
            ),
            "errors": errors,
            "status": (
                "ERROR" if invalid
                else "HEALTHY" if checked
                else "WAITING"
            ),
        }

    ranking = [
        {
            "engine": engine,
            "consistency": data["consistency_rate"],
            "checked": data["checked"],
        }
        for engine, data in engines.items()
        if data["checked"] > 0
    ]

    ranking.sort(
        key=lambda row: (
            -row["consistency"],
            -row["checked"],
        )
    )

    return {
        "center": "MATEMATIK TUTARLILIK LIGI",
        "engines": engines,
        "ranking": ranking,
    }
