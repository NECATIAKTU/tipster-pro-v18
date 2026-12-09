"""APOLLO X V2 - Adaptive distribution challenger."""

import math

from statistics import mean, pvariance

from . import apollo_x

from .math_core import (
    poisson,
    normalize_distribution,
    blend_distributions,
    build_prediction,
)


NAME = "APOLLO X"
VERSION = "2.0.0"

MIN_HISTORY = 30
MIN_TRAINING = 20
PRIOR = 10.0
TEMPERATURE = 5.0
EPSILON = 1e-12

METHODS = (
    "POISSON",
    "NEGATIVE_BINOMIAL",
    "EMPIRICAL",
)


def eligible_history(history, fixture):
    return sorted(
        [
            row for row in history
            if row["league"] == fixture["league"]
            and row["date"] < fixture["date"]
            and type(row.get("home_goals")) is int
            and type(row.get("away_goals")) is int
            and row["home_goals"] >= 0
            and row["away_goals"] >= 0
        ],
        key=lambda row: (
            row["date"],
            row["id"],
        ),
    )


def smooth(value, n, baseline, prior=PRIOR):
    return (
        value * n + baseline * prior
    ) / (n + prior)


def empirical_distribution(totals, expected):
    reference = poisson(expected)

    counts = {}

    for total in totals:
        counts[total] = (
            counts.get(total, 0.0) + 1.0
        )

    for total, probability in enumerate(reference):
        counts[total] = (
            counts.get(total, 0.0)
            + PRIOR * probability
        )

    normalizer = math.fsum(
        counts.values()
    )

    maximum = max(counts)

    return [
        counts.get(total, 0.0) / normalizer
        for total in range(maximum + 1)
    ]


def distribution_candidates(
    totals,
    expected,
    variance,
):
    expected = max(expected, 0.05)

    dispersion = max(
        0.0,
        (variance - expected)
        / max(expected ** 2, EPSILON),
    )

    dispersion = min(
        dispersion,
        2.0,
    )

    return {
        "POISSON": poisson(expected),

        "NEGATIVE_BINOMIAL":
            apollo_x.negative_binomial(
                expected,
                dispersion,
            ),

        "EMPIRICAL":
            empirical_distribution(
                totals,
                expected,
            ),
    }


def probability_at(distribution, actual):
    if actual >= len(distribution):
        return EPSILON

    return max(
        distribution[actual],
        EPSILON,
    )


def ranked_probability_loss(
    distribution,
    actual,
):
    cumulative = 0.0
    loss = 0.0

    for total in range(7):
        if total < len(distribution):
            cumulative += distribution[total]

        observed = float(actual <= total)

        loss += (
            cumulative - observed
        ) ** 2

    return loss / 7.0


def learn_distribution_weights(history):
    losses = {
        method: 0.0
        for method in METHODS
    }

    tested = 0

    totals = []

    groups = {}

    for row in history:
        groups.setdefault(
            row["date"], []
        ).append(row)

    for day in sorted(groups):
        matches = groups[day]

        if len(totals) >= MIN_HISTORY:
            expected = max(
                mean(totals),
                0.05,
            )

            variance = pvariance(
                totals
            )

            candidates = distribution_candidates(
                totals,
                expected,
                variance,
            )

            for row in matches:
                actual = (
                    row["home_goals"]
                    + row["away_goals"]
                )

                for method, distribution in (
                    candidates.items()
                ):
                    losses[method] += (
                        ranked_probability_loss(
                            distribution,
                            actual,
                        )
                    )

                tested += 1

        for row in matches:
            totals.append(
                row["home_goals"]
                + row["away_goals"]
            )

    if tested < MIN_TRAINING:
        return {
            "weights": {
                method: 1.0 / len(METHODS)
                for method in METHODS
            },

            "losses": {},
            "tested": tested,
            "status": "INSUFFICIENT_TRAINING",
        }

    averages = {
        method: (
            loss / tested
        )
        for method, loss in losses.items()
    }

    best = min(
        averages.values()
    )

    raw = {
        method: math.exp(
            -TEMPERATURE
            * (loss - best)
        )
        for method, loss in averages.items()
    }

    total = math.fsum(
        raw.values()
    )

    weights = {
        method: value / total
        for method, value in raw.items()
    }

    return {
        "weights": weights,
        "losses": averages,
        "tested": tested,
        "status": "FITTED",
    }


def goal_split(distribution, home_share):
    result = {}

    home_share = max(
        0.01,
        min(0.99, home_share),
    )

    for total, probability in enumerate(
        distribution
    ):
        for home in range(total + 1):
            away = total - home

            share = (
                math.comb(total, home)
                * home_share ** home
                * (1.0 - home_share) ** away
            )

            result[(home, away)] = (
                probability * share
            )

    return normalize_distribution(
        result
    )


def calculate(
    features,
    parameters=None,
    history=None,
    fixture=None,
):
    params = parameters or {}

    baseline = apollo_x.calculate(
        features,
        params,
    )

    if history is None or fixture is None:
        baseline["diagnostics"].update({
            "candidate_only": True,
            "candidate_version": VERSION,
            "training_status":
                "HISTORY_NOT_CONNECTED",
        })

        return baseline

    past = eligible_history(
        history,
        fixture,
    )

    if len(past) < MIN_HISTORY:
        baseline["diagnostics"].update({
            "candidate_only": True,
            "candidate_version": VERSION,
            "training_status":
                "INSUFFICIENT_HISTORY",
        })

        return baseline

    league_totals = [
        row["home_goals"]
        + row["away_goals"]
        for row in past
    ]

    expected = baseline["expected_goals"]

    total_mean = max(
        expected["total"],
        0.05,
    )

    home_share = (
        expected["home"] / total_mean
    )

    diagnostics = baseline.get(
        "diagnostics", {}
    )

    variance = diagnostics.get(
        "observed_variance",
        pvariance(league_totals),
    )

    training = learn_distribution_weights(
        past
    )

    candidates = distribution_candidates(
        league_totals,
        total_mean,
        variance,
    )

    distributions = []

    weights = []

    for method in METHODS:
        distribution = goal_split(
            candidates[method],
            home_share,
        )

        distributions.append(
            distribution
        )

        weights.append(
            training["weights"][method]
        )

    combined = blend_distributions(
        distributions,
        weights,
    )

    prediction = build_prediction(
        NAME,
        combined,
    )

    prediction["model_version"] = VERSION

    prediction["diagnostics"] = {
        **diagnostics,

        "mathematical_family":
            "ADAPTIVE_DISTRIBUTION_ENSEMBLE",

        "candidate_version": VERSION,
        "candidate_only": True,

        "distribution_methods":
            list(METHODS),

        "learned_distribution_weights":
            training["weights"],

        "historical_distribution_losses":
            training["losses"],

        "training_status":
            training["status"],

        "training_matches":
            training["tested"],

        "history_count":
            len(past),

        "total_goal_expectation":
            total_mean,

        "observed_variance":
            variance,

        "home_goal_share":
            home_share,

        "chronological_training": True,
        "same_day_leakage_protected": True,
        "automatic_promotion": False,
        "production_ready": False,
    }

    return prediction
