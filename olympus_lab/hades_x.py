"""HADES X - Goal anomaly and regime engine."""

import math

from .math_core import (
    independent_poisson,
    blend_distributions,
    build_prediction,
)

NAME = "HADES X"
VERSION = "1.0.0"


def smooth(stats, field, baseline, prior):
    n = stats.get("n", 0)

    if not n:
        return baseline

    return (
        stats[field] * n + baseline * prior
    ) / (n + prior)


def calculate(features, parameters=None):
    params = parameters or {}

    prior = float(
        params.get("prior_strength", 6.0)
    )

    sensitivity = float(
        params.get("sensitivity", 0.5)
    )

    if not (
        math.isfinite(prior)
        and prior > 0
        and 0 <= sensitivity <= 1
    ):
        raise ValueError("Invalid HADES parameters")

    league = features["league"]

    if not league.get("n"):
        raise ValueError("No league history")

    lh = max(league["home_mean"], 0.05)
    la = max(league["away_mean"], 0.05)
    base_total = lh + la

    home = features["home"]
    away = features["away"]

    hv = features["home_venue"]["10"]
    av = features["away_venue"]["10"]

    home_mean = (
        smooth(hv, "gf", lh, prior)
        + smooth(av, "ga", lh, prior)
    ) / 2

    away_mean = (
        smooth(av, "gf", la, prior)
        + smooth(hv, "ga", la, prior)
    ) / 2

    recent_total = (
        smooth(home["5"], "total",
               base_total, prior)
        + smooth(away["5"], "total",
                 base_total, prior)
    ) / 2

    long_total = (
        smooth(home["15"], "total",
               base_total, prior)
        + smooth(away["15"], "total",
                 base_total, prior)
    ) / 2

    league_variance = max(
        league["total_variance"], 0.01
    )

    anomaly = (
        recent_total - long_total
    ) / math.sqrt(league_variance)

    form_signal = math.tanh(anomaly)

    adjustment = math.exp(
        sensitivity * form_signal
    )

    home_mean *= adjustment
    away_mean *= adjustment

    team_variance = (
        smooth(
            home["15"],
            "variance_total",
            league_variance,
            prior,
        )
        + smooth(
            away["15"],
            "variance_total",
            league_variance,
            prior,
        )
    ) / 2

    expected_total = home_mean + away_mean

    excess_variance = max(
        0.0,
        team_variance - expected_total,
    )

    spread = min(
        0.75,
        math.sqrt(excess_variance)
        / max(expected_total, 0.05),
    )

    low = independent_poisson(
        home_mean * (1 - spread),
        away_mean * (1 - spread),
    )

    normal = independent_poisson(
        home_mean,
        away_mean,
    )

    high = independent_poisson(
        home_mean * (1 + spread),
        away_mean * (1 + spread),
    )

    distribution = blend_distributions(
        [low, normal, high],
        [0.25, 0.50, 0.25],
    )

    prediction = build_prediction(
        NAME, distribution
    )

    prediction["model_version"] = VERSION

    prediction["diagnostics"] = {
        "recent_goal_total": recent_total,
        "long_term_goal_total": long_total,
        "goal_anomaly": anomaly,
        "form_adjustment": adjustment,
        "team_variance": team_variance,
        "regime_spread": spread,
        "regime_weights": {
            "low": 0.25,
            "normal": 0.50,
            "high": 0.25,
        },
        "warnings": features["warnings"],
        "parameters": {
            "prior_strength": prior,
            "sensitivity": sensitivity,
        },
    }

    return prediction
