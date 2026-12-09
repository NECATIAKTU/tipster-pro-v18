"""ATHENA X V2 - Regularized regression challenger."""

import math

from collections import defaultdict
from statistics import mean

from . import athena_x

from .math_core import (
    independent_poisson,
    build_prediction,
)


NAME = "ATHENA X"
VERSION = "2.0.0"

MIN_HISTORY = 60
MIN_TRAINING = 30
REGULARIZATION = 0.10
ITERATIONS = 120
LEARNING_RATE = 0.04


FEATURE_NAMES = (
    "attack_strength",
    "opponent_defence",
    "recent_attack",
    "recent_defence",
    "venue_attack",
    "venue_defence",
    "scoring_frequency",
    "conceding_frequency",
)


def safe_mean(values, fallback):
    return mean(values) if values else fallback


def smooth(values, baseline, prior=5.0):
    return (
        sum(values) + baseline * prior
    ) / (len(values) + prior)


def bounded(value, lower, upper):
    return max(lower, min(upper, value))


def safe_log(value):
    return math.log(
        max(value, 0.05)
    )


def team_record(row, home):
    return {
        "date": row["date"],
        "gf": (
            row["home_goals"]
            if home else row["away_goals"]
        ),
        "ga": (
            row["away_goals"]
            if home else row["home_goals"]
        ),
        "venue": "home" if home else "away",
    }


def build_vector(
    team,
    opponent,
    baseline,
    overall,
    venue,
):
    general = team[-15:]
    rival = opponent[-15:]

    recent = team[-5:]
    rival_recent = opponent[-5:]

    location = [
        row for row in team
        if row["venue"] == venue
    ][-10:]

    opposite = (
        "away" if venue == "home"
        else "home"
    )

    rival_location = [
        row for row in opponent
        if row["venue"] == opposite
    ][-10:]

    attack = smooth(
        [r["gf"] for r in general],
        overall,
    )

    defence = smooth(
        [r["ga"] for r in rival],
        overall,
    )

    recent_attack = smooth(
        [r["gf"] for r in recent],
        overall,
    )

    recent_defence = smooth(
        [r["ga"] for r in rival_recent],
        overall,
    )

    venue_attack = smooth(
        [r["gf"] for r in location],
        baseline,
    )

    venue_defence = smooth(
        [r["ga"] for r in rival_location],
        baseline,
    )

    expected_frequency = (
        1 - math.exp(-overall)
    )

    scoring = smooth(
        [
            float(r["gf"] > 0)
            for r in general
        ],
        expected_frequency,
    )

    conceding = smooth(
        [
            float(r["ga"] > 0)
            for r in rival
        ],
        expected_frequency,
    )

    return [
        safe_log(attack / overall),
        safe_log(defence / overall),
        safe_log(recent_attack / overall),
        safe_log(recent_defence / overall),
        safe_log(venue_attack / baseline),
        safe_log(venue_defence / baseline),
        scoring - expected_frequency,
        conceding - expected_frequency,
    ]


def training_data(history, fixture):
    ordered = sorted(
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
            row["date"], row["id"]
        ),
    )

    teams = defaultdict(list)

    home_rows = []
    away_rows = []

    home_goals = []
    away_goals = []

    groups = defaultdict(list)

    for row in ordered:
        groups[row["date"]].append(row)

    for day in sorted(groups):
        matches = groups[day]

        lh = max(
            safe_mean(home_goals, 1.4),
            0.05,
        )

        la = max(
            safe_mean(away_goals, 1.1),
            0.05,
        )

        overall = (lh + la) / 2

        for row in matches:
            home = teams[row["home_key"]]
            away = teams[row["away_key"]]

            if (
                len(home_goals) >= MIN_TRAINING
                and len(home) >= 3
                and len(away) >= 3
            ):
                home_rows.append((
                    build_vector(
                        home,
                        away,
                        lh,
                        overall,
                        "home",
                    ),
                    row["home_goals"],
                    lh,
                ))

                away_rows.append((
                    build_vector(
                        away,
                        home,
                        la,
                        overall,
                        "away",
                    ),
                    row["away_goals"],
                    la,
                ))

        for row in matches:
            teams[row["home_key"]].append(
                team_record(row, True)
            )

            teams[row["away_key"]].append(
                team_record(row, False)
            )

            home_goals.append(
                row["home_goals"]
            )

            away_goals.append(
                row["away_goals"]
            )

    return {
        "history_count": len(ordered),
        "teams": teams,
        "home_training": home_rows,
        "away_training": away_rows,
        "home_mean": max(
            safe_mean(home_goals, 1.4),
            0.05,
        ),
        "away_mean": max(
            safe_mean(away_goals, 1.1),
            0.05,
        ),
    }


def predict_mean(vector, coefficients, baseline):
    linear = coefficients[0] + sum(
        value * coefficient
        for value, coefficient in zip(
            vector,
            coefficients[1:],
        )
    )

    linear = bounded(
        linear,
        -3.0,
        3.0,
    )

    return bounded(
        baseline * math.exp(linear),
        0.05,
        10.0,
    )


def fit_regression(rows):
    dimensions = len(FEATURE_NAMES) + 1

    coefficients = [
        0.0 for _ in range(dimensions)
    ]

    n = len(rows)

    if n < MIN_TRAINING:
        return coefficients

    for iteration in range(ITERATIONS):
        gradients = [
            0.0 for _ in range(dimensions)
        ]

        for vector, actual, baseline in rows:
            values = [1.0] + vector

            linear = sum(
                x * beta
                for x, beta in zip(
                    values,
                    coefficients,
                )
            )

            expected = baseline * math.exp(
                bounded(linear, -8.0, 8.0)
            )

            error = expected - actual

            for i, value in enumerate(values):
                gradients[i] += error * value

        rate = LEARNING_RATE / math.sqrt(
            1.0 + iteration / 40
        )

        for i in range(dimensions):
            gradient = gradients[i] / n

            if i > 0:
                gradient += (
                    REGULARIZATION
                    * coefficients[i]
                )

            coefficients[i] = bounded(
                coefficients[i]
                - rate * gradient,
                -3.0,
                3.0,
            )

    return coefficients


def calculate(
    features,
    parameters=None,
    history=None,
    fixture=None,
):
    params = parameters or {}

    baseline = athena_x.calculate(
        features,
        params,
    )

    if history is None or fixture is None:
        baseline["diagnostics"].update({
            "candidate_only": True,
            "training_status": "HISTORY_NOT_CONNECTED",
            "candidate_version": VERSION,
        })

        return baseline

    training = training_data(
        history,
        fixture,
    )

    home_rows = training["home_training"]
    away_rows = training["away_training"]

    if (
        training["history_count"] < MIN_HISTORY
        or len(home_rows) < MIN_TRAINING
        or len(away_rows) < MIN_TRAINING
    ):
        baseline["diagnostics"].update({
            "candidate_only": True,
            "candidate_version": VERSION,
            "training_status": "INSUFFICIENT_HISTORY",
            "home_training_sample": len(home_rows),
            "away_training_sample": len(away_rows),
        })

        return baseline

    home_coefficients = fit_regression(
        home_rows
    )

    away_coefficients = fit_regression(
        away_rows
    )

    lh = training["home_mean"]
    la = training["away_mean"]

    overall = (lh + la) / 2

    home = training["teams"].get(
        fixture["home_key"], []
    )

    away = training["teams"].get(
        fixture["away_key"], []
    )

    home_vector = build_vector(
        home,
        away,
        lh,
        overall,
        "home",
    )

    away_vector = build_vector(
        away,
        home,
        la,
        overall,
        "away",
    )

    home_mean = predict_mean(
        home_vector,
        home_coefficients,
        lh,
    )

    away_mean = predict_mean(
        away_vector,
        away_coefficients,
        la,
    )

    xg_weight = float(
        params.get("xg_weight", 0.40)
    )

    if not (
        math.isfinite(xg_weight)
        and 0 <= xg_weight <= 1
    ):
        raise ValueError(
            "Invalid ATHENA xG weight"
        )

    home_mean, away_mean, xg_info = (
        athena_x.xg_adjustment(
            features,
            home_mean,
            away_mean,
            xg_weight,
        )
    )

    distribution = independent_poisson(
        home_mean,
        away_mean,
    )

    prediction = build_prediction(
        NAME,
        distribution,
    )

    prediction["model_version"] = VERSION

    prediction["diagnostics"] = {
        "mathematical_family":
            "REGULARIZED_POISSON_REGRESSION",

        "candidate_version": VERSION,
        "candidate_only": True,

        "training_status": "FITTED",

        "history_count":
            training["history_count"],

        "home_training_sample":
            len(home_rows),

        "away_training_sample":
            len(away_rows),

        "feature_names":
            ["intercept"] + list(FEATURE_NAMES),

        "home_coefficients":
            home_coefficients,

        "away_coefficients":
            away_coefficients,

        "home_goal_expectation":
            home_mean,

        "away_goal_expectation":
            away_mean,

        "regularization":
            REGULARIZATION,

        "chronological_training": True,

        "same_day_leakage_protected": True,

        "automatic_promotion": False,

        "production_ready": False,

        "warnings": features["warnings"],

        **xg_info,
    }

    return prediction
