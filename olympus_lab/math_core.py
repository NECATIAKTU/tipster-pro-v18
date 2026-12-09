"""OLYMPUS LAB - Shared mathematical utilities."""

import math

from .config import GOAL_LINES
from .health import check_prediction


def normalize_distribution(weights):
    if not weights:
        raise ValueError("Empty distribution")

    for value in weights.values():
        if not math.isfinite(value) or value < 0:
            raise ValueError("Invalid probability")

    total = math.fsum(weights.values())

    if total <= 0:
        raise ValueError("Zero probability mass")

    return {
        score: value / total
        for score, value in weights.items()
    }


def poisson(mean, tolerance=1e-12):
    if not math.isfinite(mean) or mean < 0:
        raise ValueError("Invalid goal expectation")

    if mean > 100:
        raise ValueError("Unrealistic goal expectation")

    values = [math.exp(-mean)]

    for k in range(1, 501):
        values.append(values[-1] * mean / k)

        if k > mean and (
            1 - math.fsum(values) <= tolerance
        ):
            break
    else:
        raise ValueError("Distribution did not converge")

    total = math.fsum(values)

    return [p / total for p in values]


def independent_poisson(home_mean, away_mean):
    home = poisson(home_mean)
    away = poisson(away_mean)

    weights = {
        (h, a): hp * ap
        for h, hp in enumerate(home)
        for a, ap in enumerate(away)
    }

    return normalize_distribution(weights)


def goal_probabilities(distribution):
    return {
        str(line): math.fsum(
            p for (h, a), p in distribution.items()
            if h + a > line
        )
        for line in GOAL_LINES
    }


def expected_goals(distribution):
    home = math.fsum(
        h * p
        for (h, a), p in distribution.items()
    )

    away = math.fsum(
        a * p
        for (h, a), p in distribution.items()
    )

    return {
        "home": home,
        "away": away,
        "total": home + away,
    }


def build_prediction(engine, distribution):
    distribution = normalize_distribution(
        distribution
    )

    score = max(
        distribution,
        key=lambda s: (
            distribution[s],
            -sum(s),
            -s[0],
        ),
    )

    prediction = {
        "engine": engine,
        "distribution": distribution,
        "probabilities": goal_probabilities(
            distribution
        ),
        "score": score,
        "score_probability": distribution[score],
        "expected_goals": expected_goals(
            distribution
        ),
    }

    if not check_prediction(prediction):
        raise ValueError(
            "Mathematical consistency failure"
        )

    return prediction


def blend_distributions(distributions, weights):
    if len(distributions) != len(weights):
        raise ValueError("Weight count mismatch")

    if not distributions:
        raise ValueError("No distributions")

    if any(
        not math.isfinite(w) or w < 0
        for w in weights
    ):
        raise ValueError("Invalid model weights")

    if math.fsum(weights) <= 0:
        raise ValueError("Zero model weights")

    combined = {}

    for distribution, weight in zip(
        distributions, weights
    ):
        distribution = normalize_distribution(
            distribution
        )

        for score, probability in distribution.items():
            combined[score] = (
                combined.get(score, 0.0)
                + weight * probability
            )

    return normalize_distribution(combined)
