"""ZEUS X V2 - Dixon-Coles challenger model."""

import math

from . import zeus_x

from .math_core import (
    independent_poisson,
    normalize_distribution,
    build_prediction,
)


NAME = "ZEUS X"
VERSION = "2.0.0"

MIN_HISTORY = 30
MIN_EXPECTATION = 0.05
EPSILON = 1e-12


def tau(home, away, lh, la, rho):
    if home == 0 and away == 0:
        return 1.0 - lh * la * rho

    if home == 0 and away == 1:
        return 1.0 + lh * rho

    if home == 1 and away == 0:
        return 1.0 + la * rho

    if home == 1 and away == 1:
        return 1.0 - rho

    return 1.0


def rho_bounds(lh, la):
    lower = max(
        -1.0 / lh,
        -1.0 / la,
    ) + 1e-8

    upper = min(
        1.0,
        1.0 / (lh * la),
    ) - 1e-8

    return lower, upper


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


def fit_rho(history):
    n = len(history)

    if n < MIN_HISTORY:
        return {
            "rho": 0.0,
            "sample": n,
            "status": "INSUFFICIENT_HISTORY",
        }

    observations = []

    home_sum = 0.0
    away_sum = 0.0
    count = 0

    for row in history:
        home = row["home_goals"]
        away = row["away_goals"]

        if count >= MIN_HISTORY:
            lh = max(
                home_sum / count,
                MIN_EXPECTATION,
            )

            la = max(
                away_sum / count,
                MIN_EXPECTATION,
            )

            if home <= 1 and away <= 1:
                observations.append(
                    (home, away, lh, la)
                )

        home_sum += home
        away_sum += away
        count += 1

    if len(observations) < 10:
        return {
            "rho": 0.0,
            "sample": n,
            "status": "LOW_SCORE_SAMPLE",
        }

    lower = max(
        rho_bounds(lh, la)[0]
        for _, _, lh, la in observations
    )

    upper = min(
        rho_bounds(lh, la)[1]
        for _, _, lh, la in observations
    )

    if lower >= upper:
        return {
            "rho": 0.0,
            "sample": n,
            "status": "INVALID_BOUNDS",
        }

    def objective(rho):
        values = []

        for home, away, lh, la in observations:
            correction = tau(
                home,
                away,
                lh,
                la,
                rho,
            )

            if correction <= 0:
                return float("-inf")

            values.append(
                math.log(correction)
            )

        penalty = 5.0 * rho ** 2

        return math.fsum(values) - penalty

    left = lower
    right = upper

    for _ in range(50):
        first = left + (right - left) / 3
        second = right - (right - left) / 3

        if objective(first) < objective(second):
            left = first
        else:
            right = second

    rho = (left + right) / 2

    if objective(rho) <= objective(0.0):
        rho = 0.0

    return {
        "rho": rho,
        "sample": n,
        "low_score_sample": len(observations),
        "status": "FITTED",
    }


def corrected_distribution(lh, la, rho):
    lower, upper = rho_bounds(lh, la)

    effective_rho = max(
        lower,
        min(upper, rho),
    )

    original = independent_poisson(
        lh,
        la,
    )

    corrected = {}

    for (home, away), probability in original.items():
        factor = tau(
            home,
            away,
            lh,
            la,
            effective_rho,
        )

        if not math.isfinite(factor) or factor <= 0:
            raise ValueError(
                "Invalid Dixon-Coles correction"
            )

        corrected[(home, away)] = (
            probability * factor
        )

    return (
        normalize_distribution(corrected),
        effective_rho,
    )


def calculate(
    features,
    parameters=None,
    history=None,
    fixture=None,
):
    params = parameters or {}

    baseline = zeus_x.calculate(
        features,
        params,
    )

    expected = baseline["expected_goals"]

    lh = max(
        expected["home"],
        MIN_EXPECTATION,
    )

    la = max(
        expected["away"],
        MIN_EXPECTATION,
    )

    if history is not None and fixture is not None:
        past = eligible_history(
            history,
            fixture,
        )

        fitted = fit_rho(past)

    else:
        fitted = {
            "rho": 0.0,
            "sample": 0,
            "status": "HISTORY_NOT_CONNECTED",
        }

    distribution, effective_rho = (
        corrected_distribution(
            lh,
            la,
            fitted["rho"],
        )
    )

    prediction = build_prediction(
        NAME,
        distribution,
    )

    prediction["model_version"] = VERSION

    prediction["diagnostics"] = {
        **baseline.get("diagnostics", {}),

        "mathematical_family": "DIXON_COLES",
        "candidate_version": VERSION,
        "candidate_only": True,

        "home_goal_expectation": lh,
        "away_goal_expectation": la,

        "fitted_rho": fitted["rho"],
        "effective_rho": effective_rho,

        "rho_training_sample": fitted["sample"],

        "low_score_sample": fitted.get(
            "low_score_sample", 0
        ),

        "training_status": fitted["status"],

        "chronological_training": True,
        "automatic_promotion": False,
        "production_ready": False,
    }

    return prediction
