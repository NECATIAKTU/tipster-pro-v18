"""OLYMPUS LAB - System Health Center."""

import json
import math
from datetime import datetime, timezone

from .config import ENGINES, GOAL_LINES, VERSION
from .data_loader import load_data


def check_data(data):
    checks = []
    health = data["health"]

    def add(name, ok, detail):
        checks.append({
            "name": name,
            "status": "OK" if ok else "WARNING",
            "detail": detail,
        })

    add(
        "HISTORY",
        health["history_count"] > 0,
        health["history_count"],
    )

    add(
        "FIXTURES",
        health["fixture_count"] > 0,
        health["fixture_count"],
    )

    add(
        "LEAGUES",
        health["league_count"] > 0,
        health["league_count"],
    )

    for league, counts in health["leagues"].items():
        if counts["fixtures"] > 0:
            add(
                "LEAGUE_" + league,
                counts["history"] > 0,
                counts,
            )

    return checks


def check_probabilities(probabilities):
    try:
        values = [
            probabilities[str(line)]
            for line in GOAL_LINES
        ]

        return (
            all(
                type(p) in (int, float)
                and math.isfinite(p)
                and 0 <= p <= 1
                for p in values
            )
            and values == sorted(
                values, reverse=True
            )
        )

    except (KeyError, TypeError, ValueError):
        return False


def check_distribution(distribution):
    if not isinstance(distribution, dict):
        return False

    if not distribution:
        return False

    for score, probability in distribution.items():
        if (
            not isinstance(score, tuple)
            or len(score) != 2
            or any(
                type(g) is not int or g < 0
                for g in score
            )
            or type(probability) not in (int, float)
            or not math.isfinite(probability)
            or probability < 0
            or probability > 1
        ):
            return False

    return math.isclose(
        sum(distribution.values()),
        1.0,
        abs_tol=1e-8,
    )


def check_prediction(prediction):
    try:
        distribution = prediction["distribution"]
        probabilities = prediction["probabilities"]
        score = tuple(prediction["score"])

        if not check_distribution(distribution):
            return False

        if not check_probabilities(probabilities):
            return False

        if score not in distribution:
            return False

        if distribution[score] < max(
            distribution.values()
        ) - 1e-8:
            return False

        for line in GOAL_LINES:
            expected = sum(
                p for (h, a), p
                in distribution.items()
                if h + a > line
            )

            if not math.isclose(
                expected,
                probabilities[str(line)],
                abs_tol=1e-8,
            ):
                return False

        return True

    except (KeyError, TypeError, ValueError):
        return False


def health_report(data=None):
    report = {
        "system": "OLYMPUS LAB",
        "version": VERSION,
        "timestamp": datetime.now(
            timezone.utc
        ).isoformat(),
        "engines": {
            name: "NOT_TESTED"
            for name in ENGINES
        },
        "checks": [],
        "status": "NOT_READY",
        "production_ready": False,
    }

    try:
        if data is None:
            data = load_data()

        report["checks"] = check_data(data)
        report["data"] = data["health"]

        warnings = [
            item for item in report["checks"]
            if item["status"] != "OK"
        ]

        report["status"] = (
            "WARNING" if warnings
            else "DATA_OK"
        )

    except Exception as error:
        report["status"] = "CRITICAL"
        report["error"] = str(error)

    return report


if __name__ == "__main__":
    print(json.dumps(
        health_report(),
        ensure_ascii=False,
        indent=2,
    ))
