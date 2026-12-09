"""CHAOS X - Adaptive hybrid probability engine."""

import math

from .config import GOAL_LINES
from .health import check_prediction
from .math_core import (
    blend_distributions,
    build_prediction,
)

NAME = "CHAOS X"
VERSION = "1.0.0"

BASE_ENGINES = (
    "ZEUS X",
    "ATHENA X",
    "APOLLO X",
    "ODIN X",
    "HADES X",
)


def fixture_profile(features):
    home = features["home"]["10"]
    away = features["away"]["10"]
    league = features["league"]

    if not home.get("n") or not away.get("n"):
        return "LOW_DATA"

    total = (
        home["total"] + away["total"]
    ) / 2

    baseline = league["total_mean"]

    if total > baseline * 1.15:
        return "HIGH_GOAL"

    if total < baseline * 0.85:
        return "LOW_GOAL"

    return "BALANCED"


def model_loss(record):
    if not isinstance(record, dict):
        return None, 0

    n = record.get("n", 0)
    loss = record.get("loss")

    if (
        type(n) is not int
        or n <= 0
        or type(loss) not in (int, float)
        or not math.isfinite(loss)
        or loss < 0
    ):
        return None, 0

    return loss, n


def learned_loss(state, engine, league, profile):
    records = state.get(engine, {})

    scopes = (
        ("global", 1.0),
        ("league:" + league, 2.0),
        ("profile:" + profile, 1.5),
        ("league:" + league + ":" + profile, 3.0),
    )

    numerator = 0.25 * 30
    denominator = 30

    for scope, importance in scopes:
        loss, n = model_loss(
            records.get(scope, {})
        )

        if n:
            weight = (
                n / (n + 30)
            ) * importance * 30

            numerator += loss * weight
            denominator += weight

    return numerator / denominator


def calculate(
    features,
    predictions,
    league,
    state=None,
    parameters=None,
):
    state = state or {}
    params = parameters or {}

    temperature = float(
        params.get("temperature", 4.0)
    )

    if not (
        math.isfinite(temperature)
        and 0 < temperature <= 20
    ):
        raise ValueError("Invalid CHAOS parameters")

    profile = fixture_profile(features)

    available = {}
    losses = {}

    for engine in BASE_ENGINES:
        prediction = predictions.get(engine)

        if prediction is None:
            continue

        if not check_prediction(prediction):
            continue

        available[engine] = prediction

        losses[engine] = learned_loss(
            state,
            engine,
            league,
            profile,
        )

    if len(available) < 2:
        raise ValueError(
            "Insufficient valid base engines"
        )

    best_loss = min(losses.values())

    raw_weights = {
        engine: math.exp(
            -temperature * (
                losses[engine] - best_loss
            )
        )
        for engine in available
    }

    total_weight = math.fsum(
        raw_weights.values()
    )

    weights = {
        engine: weight / total_weight
        for engine, weight in raw_weights.items()
    }

    distribution = blend_distributions(
        [
            available[e]["distribution"]
            for e in available
        ],
        [
            weights[e]
            for e in available
        ],
    )

    prediction = build_prediction(
        NAME, distribution
    )

    disagreement = {}

    for line in GOAL_LINES:
        key = str(line)

        values = [
            p["probabilities"][key]
            for p in available.values()
        ]

        disagreement[key] = (
            max(values) - min(values)
        )

    prediction["model_version"] = VERSION

    prediction["diagnostics"] = {
        "fixture_profile": profile,
        "engine_weights": weights,
        "historical_losses": losses,
        "model_disagreement": disagreement,
        "available_engines": list(available),
        "missing_engines": [
            e for e in BASE_ENGINES
            if e not in available
        ],
        "learning_state_available": bool(state),
        "warnings": features["warnings"],
        "parameters": {
            "temperature": temperature,
        },
    }

    return prediction
