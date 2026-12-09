"""CHAOS X V2 - Chronological adaptive meta model."""

import math

from collections import defaultdict

from .config import GOAL_LINES

from .health import check_prediction

from .math_core import (
    blend_distributions,
    build_prediction,
)


NAME = "CHAOS X"
VERSION = "2.0.0"

BASE_ENGINES = (
    "ZEUS X",
    "ATHENA X",
    "APOLLO X",
    "ODIN X",
    "HADES X",
)

PRIOR_SAMPLE = 30.0
PRIOR_LOSS = 0.25

TEMPERATURE = 12.0

MIN_VALID_ENGINES = 2


def new_record():
    return {
        "n": 0,
        "loss_sum": 0.0,
    }


def new_state():
    return {
        "version": VERSION,
        "engines": {
            engine: {}
            for engine in BASE_ENGINES
        },
        "learned_matches": 0,
    }


def fixture_profile(features):
    league = features["league"]

    home = features["home"]["10"]

    away = features["away"]["10"]

    if not home.get("n") or not away.get("n"):
        return "LOW_DATA"

    baseline = league["total_mean"]

    expected = (
        home["total"]
        + away["total"]
    ) / 2.0

    variance = max(
        league.get("total_variance", 0.0),
        0.01,
    )

    signal = (
        expected - baseline
    ) / math.sqrt(variance)

    if signal > 0.25:
        return "HIGH_GOAL"

    if signal < -0.25:
        return "LOW_GOAL"

    return "BALANCED"


def scopes(league, profile):
    return (
        "global",
        "league:" + league,
        "profile:" + profile,
        "joint:" + league + ":" + profile,
    )


def valid_probability(value):
    return (
        type(value) in (int, float)
        and math.isfinite(value)
        and 0 <= value <= 1
    )


def calculate_loss(prediction, actual):
    total_goals = sum(actual)

    probabilities = prediction.get(
        "probabilities", {}
    )

    losses = []

    for line in GOAL_LINES:
        key = str(line)

        probability = probabilities.get(key)

        if not valid_probability(probability):
            raise ValueError(
                "Invalid learning probability"
            )

        observed = float(
            total_goals > line
        )

        loss = (
            probability - observed
        ) ** 2

        losses.append(loss)

    return math.fsum(losses) / len(losses)


def update_record(record, loss):
    record["n"] += 1

    record["loss_sum"] += loss


def update_state(
    state,
    predictions,
    actual,
    league,
    profile,
):
    if not (
        isinstance(actual, (tuple, list))
        and len(actual) == 2
        and all(
            type(value) is int
            and value >= 0
            for value in actual
        )
    ):
        raise ValueError(
            "Invalid actual score"
        )

    prepared = {}

    for engine in BASE_ENGINES:
        prediction = predictions.get(engine)

        if prediction is None:
            continue

        prepared[engine] = calculate_loss(
            prediction,
            actual,
        )

    if not prepared:
        return state

    engines = state.setdefault(
        "engines", {}
    )

    for engine, loss in prepared.items():
        records = engines.setdefault(
            engine, {}
        )

        for scope in scopes(
            league,
            profile,
        ):
            record = records.setdefault(
                scope,
                new_record(),
            )

            update_record(
                record,
                loss,
            )

    state["learned_matches"] = (
        state.get("learned_matches", 0)
        + 1
    )

    return state


def valid_record(record):
    if not isinstance(record, dict):
        return False

    n = record.get("n")

    loss = record.get("loss_sum")

    return (
        type(n) is int
        and n > 0
        and type(loss) in (int, float)
        and math.isfinite(loss)
        and 0 <= loss <= n
    )


def posterior_loss(record, prior_loss):
    if not valid_record(record):
        return prior_loss, 0

    n = record["n"]

    loss = (
        record["loss_sum"]
        + PRIOR_SAMPLE * prior_loss
    ) / (
        n + PRIOR_SAMPLE
    )

    return loss, n


def learned_loss(
    state,
    engine,
    league,
    profile,
):
    records = state.get(
        "engines", {}
    ).get(
        engine, {}
    )

    global_loss, global_n = posterior_loss(
        records.get("global"),
        PRIOR_LOSS,
    )

    league_loss, league_n = posterior_loss(
        records.get(
            "league:" + league
        ),
        global_loss,
    )

    profile_loss, profile_n = posterior_loss(
        records.get(
            "profile:" + profile
        ),
        global_loss,
    )

    contextual_prior = (
        league_loss + profile_loss
    ) / 2.0

    contextual_loss, contextual_n = (
        posterior_loss(
            records.get(
                "joint:"
                + league
                + ":"
                + profile
            ),
            contextual_prior,
        )
    )

    return {
        "loss": contextual_loss,

        "global_loss": global_loss,

        "league_loss": league_loss,

        "profile_loss": profile_loss,

        "global_sample": global_n,

        "league_sample": league_n,

        "profile_sample": profile_n,

        "contextual_sample": contextual_n,
    }


def calculate_weights(
    losses,
    temperature,
):
    best = min(
        value["loss"]
        for value in losses.values()
    )

    raw = {
        engine: math.exp(
            -temperature
            * (value["loss"] - best)
        )
        for engine, value in losses.items()
    }

    total = math.fsum(
        raw.values()
    )

    if total <= 0:
        raise ValueError(
            "Invalid CHAOS weight mass"
        )

    return {
        engine: value / total
        for engine, value in raw.items()
    }


def calculate(
    features,
    predictions,
    league,
    state=None,
    parameters=None,
):
    state = state or new_state()

    parameters = parameters or {}

    temperature = float(
        parameters.get(
            "temperature",
            TEMPERATURE,
        )
    )

    if not (
        math.isfinite(temperature)
        and 0 < temperature <= 30
    ):
        raise ValueError(
            "Invalid CHAOS temperature"
        )

    profile = fixture_profile(
        features
    )

    available = {}

    losses = {}

    rejected = []

    for engine in BASE_ENGINES:
        prediction = predictions.get(
            engine
        )

        if prediction is None:
            rejected.append(engine)
            continue

        if not check_prediction(prediction):
            rejected.append(engine)
            continue

        available[engine] = prediction

        losses[engine] = learned_loss(
            state,
            engine,
            league,
            profile,
        )

    if len(available) < MIN_VALID_ENGINES:
        raise ValueError(
            "Insufficient valid candidate engines"
        )

    weights = calculate_weights(
        losses,
        temperature,
    )

    distribution = blend_distributions(
        [
            prediction["distribution"]
            for prediction in available.values()
        ],
        [
            weights[engine]
            for engine in available
        ],
    )

    prediction = build_prediction(
        NAME,
        distribution,
    )

    prediction["model_version"] = VERSION

    disagreement = {}

    weighted_uncertainty = {}

    for line in GOAL_LINES:
        key = str(line)

        values = [
            item["probabilities"][key]
            for item in available.values()
        ]

        disagreement[key] = (
            max(values) - min(values)
        )

        center = prediction[
            "probabilities"
        ][key]

        variance = math.fsum(
            weights[engine]
            * (
                item["probabilities"][key]
                - center
            ) ** 2

            for engine, item
            in available.items()
        )

        weighted_uncertainty[key] = (
            math.sqrt(
                max(variance, 0.0)
            )
        )

    learning_available = any(
        item["global_sample"] > 0
        for item in losses.values()
    )

    prediction["diagnostics"] = {
        "mathematical_family":
            "ADAPTIVE_META_ENSEMBLE",

        "candidate_version": VERSION,

        "candidate_only": True,

        "fixture_profile": profile,

        "engine_weights": weights,

        "historical_losses": losses,

        "model_disagreement":
            disagreement,

        "weighted_uncertainty":
            weighted_uncertainty,

        "available_engines":
            list(available),

        "missing_engines":
            rejected,

        "learning_state_available":
            learning_available,

        "learned_matches":
            state.get(
                "learned_matches", 0
            ),

        "training_status": (
            "LEARNING_ACTIVE"
            if learning_available
            else "COLD_START"
        ),

        "temperature":
            temperature,

        "automatic_promotion": False,

        "production_ready": False,

        "warnings":
            features["warnings"],
    }

    return prediction
