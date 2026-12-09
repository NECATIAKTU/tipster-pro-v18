
"""OLYMPUS LAB - Independent mathematical decision laboratory."""

import math

from .config import ENGINES, GOAL_LINES


VERSION = "2.0.0"

PILOT_WEIGHTS = {
    engine: 0.50
    for engine in ENGINES
}

DECISION_METHODS = (
    "LEGACY",
    "STANDARDIZED",
    "BALANCED",
    "INFORMATION",
)

DEFAULT_METHOD = "LEGACY"

EPSILON = 1e-9


def valid_probability(value):
    return (
        type(value) in (int, float)
        and math.isfinite(value)
        and 0 <= value <= 1
    )


def bounded(value):
    return max(
        EPSILON,
        min(1.0 - EPSILON, value),
    )


def calculate_scores(
    probability,
    baseline,
    weight,
):
    advantage = probability - baseline

    variance = max(
        baseline * (1.0 - baseline),
        EPSILON,
    )

    standardized = (
        advantage / math.sqrt(variance)
    )

    balanced = (
        standardized * probability
    )

    p = bounded(probability)
    b = bounded(baseline)

    divergence = (
        p * math.log(p / b)
        + (1.0 - p)
        * math.log(
            (1.0 - p) / (1.0 - b)
        )
    )

    information = (
        math.copysign(
            max(0.0, divergence),
            advantage,
        )
        if advantage != 0
        else 0.0
    )

    return {
        "LEGACY": (
            weight * probability
            + (1.0 - weight) * advantage
        ),
        "STANDARDIZED": standardized,
        "BALANCED": balanced,
        "INFORMATION": information,
    }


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

    method = parameters.get(
        "decision_method",
        DEFAULT_METHOD,
    )

    if method not in DECISION_METHODS:
        raise ValueError(
            "Unknown decision method"
        )

    weight = float(
        parameters.get(
            "probability_weight",
            PILOT_WEIGHTS[engine],
        )
    )

    if (
        not math.isfinite(weight)
        or not 0 <= weight <= 1
    ):
        raise ValueError(
            "Invalid decision weight"
        )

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
            observed = correction.get(
                "observed"
            )

            expected = correction.get(
                "expected"
            )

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

        scores = calculate_scores(
            adjusted,
            baseline,
            weight,
        )

        candidates.append({
            "line": line,
            "probability": probability,
            "adjusted_probability": adjusted,
            "league_baseline": baseline,
            "baseline_advantage": advantage,
            "decision_score": scores[method],
            "method_scores": scores,
            "calibration_sample": sample,
            "positive_advantage": advantage > 0,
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
        "decision_method": method,
        "status": (
            "CANDIDATES_AVAILABLE"
            if candidates
            else "INSUFFICIENT_DATA"
        ),
        "candidates": candidates,
        "validated": False,
        "production_ready": False,
    }


def compare_methods(candidates):
    comparisons = {}

    for method in DECISION_METHODS:
        if not candidates:
            comparisons[method] = None
            continue

        ranked = sorted(
            candidates,
            key=lambda row: (
                -row["method_scores"][method],
                -row["adjusted_probability"],
                row["line"],
            ),
        )

        first = ranked[0]

        comparisons[method] = {
            "line": first["line"],
            "probability": first[
                "adjusted_probability"
            ],
            "league_baseline": first[
                "league_baseline"
            ],
            "baseline_advantage": first[
                "baseline_advantage"
            ],
            "decision_score": first[
                "method_scores"
            ][method],
            "positive_advantage": first[
                "positive_advantage"
            ],
        }

    return comparisons


def build_decision_report(results):
    report = {
        "version": VERSION,
        "mode": "SHADOW_PILOT",
        "default_method": DEFAULT_METHOD,
        "experimental_methods": list(
            DECISION_METHODS
        ),
        "production_ready": False,
        "automatic_promotion": False,
        "engines": {
            engine: {
                "evaluated": 0,
                "missing": 0,
                "categories": {
                    str(line): 0
                    for line in GOAL_LINES
                },
                "method_comparisons": {
                    method: {
                        "evaluated": 0,
                        "positive_advantage": 0,
                        "categories": {
                            str(line): 0
                            for line in GOAL_LINES
                        },
                    }
                    for method in DECISION_METHODS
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

            prediction = {
                **prediction,
                "engine": engine,
            }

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

            comparisons = compare_methods(
                candidates
            )

            for method, choice in comparisons.items():
                if choice is None:
                    continue

                section = target[
                    "method_comparisons"
                ][method]

                section["evaluated"] += 1

                section["categories"][
                    str(choice["line"])
                ] += 1

                if choice["positive_advantage"]:
                    section[
                        "positive_advantage"
                    ] += 1

            target["matches"].append({
                "match_id": fixture.get("id"),
                "league": fixture.get("league"),
                "home": fixture.get("home"),
                "away": fixture.get("away"),
                "kickoff": fixture.get("kickoff"),
                "experimental_line": first["line"],
                "candidates": candidates,
                "method_comparisons": comparisons,
            })

    return report
