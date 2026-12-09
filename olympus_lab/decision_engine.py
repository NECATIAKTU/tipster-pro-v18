
"""OLYMPUS LAB 2.0 - Experimental goal decision engine."""

import math

from .config import ENGINES, GOAL_LINES


VERSION = "1.0.0"

PILOT_WEIGHTS = {
    "ZEUS X": 0.50,
    "ATHENA X": 0.50,
    "APOLLO X": 0.50,
    "ODIN X": 0.50,
    "HADES X": 0.50,
    "CHAOS X": 0.50,
}


def valid_probability(value):
    return (
        type(value) in (int, float)
        and math.isfinite(value)
        and 0 <= value <= 1
    )


def evaluate_prediction(
    prediction,
    league_baseline,
    calibration=None,
    parameters=None,
):
    calibration = calibration or {}
    parameters = parameters or {}

    engine = prediction.get("engine")

    if engine not in ENGINES:
        raise ValueError("Unknown engine")

    probabilities = prediction.get(
        "probabilities", {}
    )

    weight = float(
        parameters.get(
            "probability_weight",
            PILOT_WEIGHTS[engine],
        )
    )

    if not math.isfinite(weight) or not 0 <= weight <= 1:
        raise ValueError("Invalid decision weight")

    candidates = []

    for line in GOAL_LINES:
        key = str(line)

        probability = probabilities.get(key)
        baseline = league_baseline.get(key)

        if not (
            valid_probability(probability)
            and valid_probability(baseline)
        ):
            continue

        correction = calibration.get(key, {})
        adjusted = probability
        sample = 0

        if isinstance(correction, dict):
            observed = correction.get("observed")
            expected = correction.get("expected")
            n = correction.get("n", 0)

            if (
                valid_probability(observed)
                and valid_probability(expected)
                and type(n) is int
                and n > 0
            ):
                reliability = n / (n + 50)

                adjusted = max(
                    0.0,
                    min(
                        1.0,
                        probability
                        + reliability
                        * (observed - expected),
                    ),
                )

                sample = n

        advantage = adjusted - baseline

        decision_score = (
            weight * adjusted
            + (1 - weight) * advantage
        )

        candidates.append({
            "line": line,
            "probability": probability,
            "adjusted_probability": adjusted,
            "league_baseline": baseline,
            "baseline_advantage": advantage,
            "decision_score": decision_score,
            "calibration_sample": sample,
        })

    candidates.sort(
        key=lambda row: (
            -row["decision_score"],
            -row["adjusted_probability"],
            row["line"],
        )
    )

    return {
        "engine": engine,
        "version": VERSION,
        "mode": "SHADOW_PILOT",
        "status": (
            "CANDIDATES_AVAILABLE"
            if candidates
            else "INSUFFICIENT_DATA"
        ),
        "candidates": candidates,
        "validated": False,
        "production_ready": False,
    }


def build_decision_report(results):
    report = {
        "version": VERSION,
        "mode": "SHADOW_PILOT",
        "production_ready": False,
        "engines": {
            engine: {
                "evaluated": 0,
                "missing": 0,
                "categories": {
                    str(line): 0
                    for line in GOAL_LINES
                },
                "matches": [],
            }
            for engine in ENGINES
        },
    }

    for row in results.get("matches", []):
        fixture = row.get("match", {})
        features = row.get("features", {})

        baseline = features.get(
            "league", {}
        ).get("over", {})

        predictions = row.get(
            "predictions", {}
        )

        for engine in ENGINES:
            target = report["engines"][engine]
            prediction = predictions.get(engine)

            if not prediction:
                target["missing"] += 1
                continue

            decision = evaluate_prediction(
                prediction,
                baseline,
            )

            candidates = decision["candidates"]

            if not candidates:
                target["missing"] += 1
                continue

            target["evaluated"] += 1

            first = candidates[0]

            target["categories"][
                str(first["line"])
            ] += 1

            target["matches"].append({
                "match_id": fixture.get("id"),
                "league": fixture.get("league"),
                "home": fixture.get("home"),
                "away": fixture.get("away"),
                "kickoff": fixture.get("kickoff"),
                "experimental_line": first["line"],
                "candidates": candidates,
            })

    return report
