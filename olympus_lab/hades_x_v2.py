"""HADES X V2 - Markov regime transition challenger."""

import math

from collections import defaultdict
from statistics import mean

from . import hades_x

from .math_core import (
    independent_poisson,
    blend_distributions,
    build_prediction,
)


NAME = "HADES X"
VERSION = "2.0.0"

MIN_HISTORY = 30
MIN_TEAM_SAMPLE = 5

PRIOR_STRENGTH = 10.0

REGIMES = (
    "LOW",
    "NORMAL",
    "HIGH",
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


def quantile(values, probability):
    ordered = sorted(values)

    if not ordered:
        raise ValueError(
            "Empty quantile sample"
        )

    position = (
        len(ordered) - 1
    ) * probability

    lower = int(position)

    upper = min(
        lower + 1,
        len(ordered) - 1,
    )

    fraction = position - lower

    return (
        ordered[lower] * (1 - fraction)
        + ordered[upper] * fraction
    )


def regime_boundaries(history):
    totals = [
        row["home_goals"]
        + row["away_goals"]
        for row in history
    ]

    lower = math.floor(
        quantile(totals, 1.0 / 3.0)
    )

    upper = math.floor(
        quantile(totals, 2.0 / 3.0)
    )

    if upper <= lower:
        upper = lower + 1

    return lower, upper


def classify(total, boundaries):
    lower, upper = boundaries

    if total <= lower:
        return "LOW"

    if total <= upper:
        return "NORMAL"

    return "HIGH"


def new_matrix():
    return {
        source: {
            target: 0
            for target in REGIMES
        }
        for source in REGIMES
    }


def normalize(values):
    total = math.fsum(
        values.values()
    )

    if total <= 0:
        return {
            key: 1.0 / len(values)
            for key in values
        }

    return {
        key: value / total
        for key, value in values.items()
    }


def team_sequences(
    history,
    boundaries,
):
    teams = defaultdict(list)

    for row in history:
        total = (
            row["home_goals"]
            + row["away_goals"]
        )

        regime = classify(
            total,
            boundaries,
        )

        teams[row["home_key"]].append({
            "date": row["date"],
            "regime": regime,
            "venue": "home",
            "total": total,
        })

        teams[row["away_key"]].append({
            "date": row["date"],
            "regime": regime,
            "venue": "away",
            "total": total,
        })

    return teams


def count_transitions(sequence):
    matrix = new_matrix()

    for previous, current in zip(
        sequence,
        sequence[1:],
    ):
        if previous["date"] >= current["date"]:
            continue

        source = previous["regime"]

        target = current["regime"]

        matrix[source][target] += 1

    return matrix


def league_transitions(teams):
    matrix = new_matrix()

    for sequence in teams.values():
        local = count_transitions(
            sequence
        )

        for source in REGIMES:
            for target in REGIMES:
                matrix[source][target] += (
                    local[source][target]
                )

    return matrix


def regime_frequency(
    history,
    boundaries,
):
    counts = {
        regime: 1.0
        for regime in REGIMES
    }

    for row in history:
        total = (
            row["home_goals"]
            + row["away_goals"]
        )

        regime = classify(
            total,
            boundaries,
        )

        counts[regime] += 1

    return normalize(counts)


def league_probabilities(
    matrix,
    frequency,
):
    result = {}

    for source in REGIMES:
        values = {
            target: (
                matrix[source][target]
                + PRIOR_STRENGTH
                * frequency[target]
            )
            for target in REGIMES
        }

        result[source] = normalize(
            values
        )

    return result


def team_probabilities(
    sequence,
    league_matrix,
    frequency,
):
    if len(sequence) < MIN_TEAM_SAMPLE:
        return {
            "probabilities": dict(
                frequency
            ),
            "sample": len(sequence),
            "last_regime": None,
            "status": "LOW_TEAM_SAMPLE",
            "reliability": 0.0,
        }

    last = sequence[-1]["regime"]

    matrix = count_transitions(
        sequence
    )

    counts = matrix[last]

    transition_sample = sum(
        counts.values()
    )

    prior = league_matrix[last]

    values = {
        regime: (
            counts[regime]
            + PRIOR_STRENGTH
            * prior[regime]
        )
        for regime in REGIMES
    }

    reliability = (
        transition_sample
        / (
            transition_sample
            + PRIOR_STRENGTH
        )
    )

    return {
        "probabilities": normalize(
            values
        ),

        "sample": len(sequence),

        "transition_sample":
            transition_sample,

        "last_regime": last,

        "status": "FITTED",

        "reliability": reliability,
    }


def combine_probabilities(
    home,
    away,
    frequency,
):
    home_weight = home["reliability"]

    away_weight = away["reliability"]

    total_weight = (
        1.0
        + home_weight
        + away_weight
    )

    values = {}

    for regime in REGIMES:
        values[regime] = (
            frequency[regime]

            + home_weight
            * home["probabilities"][regime]

            + away_weight
            * away["probabilities"][regime]

        ) / total_weight

    return normalize(values)


def regime_expectations(
    history,
    boundaries,
):
    groups = {
        regime: []
        for regime in REGIMES
    }

    totals = []

    for row in history:
        total = (
            row["home_goals"]
            + row["away_goals"]
        )

        totals.append(total)

        regime = classify(
            total,
            boundaries,
        )

        groups[regime].append(
            total
        )

    baseline = max(
        mean(totals),
        0.05,
    )

    expectations = {}

    for regime, values in groups.items():
        n = len(values)

        expectations[regime] = (
            sum(values)
            + baseline
            * PRIOR_STRENGTH
        ) / (
            n + PRIOR_STRENGTH
        )

    return expectations


def condition_distribution(
    distribution,
    regime,
    boundaries,
):
    selected = {
        score: probability
        for score, probability
        in distribution.items()

        if classify(
            sum(score),
            boundaries,
        ) == regime
    }

    total = math.fsum(
        selected.values()
    )

    if total <= 0:
        raise ValueError(
            "Empty regime distribution"
        )

    return {
        score: probability / total
        for score, probability
        in selected.items()
    }


def fallback_prediction(
    features,
    parameters,
    status,
    sample=0,
):
    prediction = hades_x.calculate(
        features,
        parameters,
    )

    prediction["diagnostics"].update({
        "candidate_only": True,
        "candidate_version": VERSION,
        "training_status": status,
        "training_sample": sample,
        "fallback_used": True,
        "automatic_promotion": False,
        "production_ready": False,
    })

    return prediction


def calculate(
    features,
    parameters=None,
    history=None,
    fixture=None,
):
    params = parameters or {}

    if history is None or fixture is None:
        return fallback_prediction(
            features,
            params,
            "HISTORY_NOT_CONNECTED",
        )

    past = eligible_history(
        history,
        fixture,
    )

    if len(past) < MIN_HISTORY:
        return fallback_prediction(
            features,
            params,
            "INSUFFICIENT_HISTORY",
            len(past),
        )

    boundaries = regime_boundaries(
        past
    )

    teams = team_sequences(
        past,
        boundaries,
    )

    frequency = regime_frequency(
        past,
        boundaries,
    )

    matrix = league_transitions(
        teams
    )

    league_matrix = league_probabilities(
        matrix,
        frequency,
    )

    home = team_probabilities(
        teams.get(
            fixture["home_key"], []
        ),
        league_matrix,
        frequency,
    )

    away = team_probabilities(
        teams.get(
            fixture["away_key"], []
        ),
        league_matrix,
        frequency,
    )

    learned_weights = (
        combine_probabilities(
            home,
            away,
            frequency,
        )
    )

    expectations = regime_expectations(
        past,
        boundaries,
    )

    baseline = hades_x.calculate(
        features,
        params,
    )

    expected = baseline[
        "expected_goals"
    ]

    lh = max(
        expected["home"],
        0.05,
    )

    la = max(
        expected["away"],
        0.05,
    )

    total_mean = lh + la

    home_share = lh / total_mean

    league_total = max(
        features["league"]["total_mean"],
        0.05,
    )

    distributions = []

    weights = []

    regime_means = {}

    for regime in REGIMES:
        regime_mean = max(
            0.05,

            total_mean
            * expectations[regime]
            / league_total,
        )

        regime_means[regime] = (
            regime_mean
        )

        distribution = (
            independent_poisson(
                regime_mean * home_share,

                regime_mean
                * (1.0 - home_share),
            )
        )

        distribution = (
            condition_distribution(
                distribution,
                regime,
                boundaries,
            )
        )

        distributions.append(
            distribution
        )

        weights.append(
            learned_weights[regime]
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
        "mathematical_family":
            "MARKOV_REGIME_TRANSITION",

        "candidate_version": VERSION,

        "candidate_only": True,

        "training_status": "FITTED",

        "training_sample": len(past),

        "regime_boundaries": {
            "low_max": boundaries[0],
            "normal_max": boundaries[1],
        },

        "league_regime_frequency":
            frequency,

        "league_transition_counts":
            matrix,

        "league_transition_probabilities":
            league_matrix,

        "home_regime_profile":
            home,

        "away_regime_profile":
            away,

        "learned_regime_weights":
            learned_weights,

        "historical_regime_expectations":
            expectations,

        "scenario_input_means":
            regime_means,

        "original_goal_expectation":
            total_mean,

        "teams_in_model":
            len(teams),

        "fallback_used": False,

        "chronological_training": True,

        "same_day_leakage_protected": True,

        "automatic_promotion": False,

        "production_ready": False,

        "warnings":
            features["warnings"],
    }

    return prediction
