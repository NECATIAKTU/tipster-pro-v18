"""ODIN X - Bayesian predictive engine."""

import math

from .math_core import build_prediction

NAME = "ODIN X"
VERSION = "1.0.0"


def posterior(base, observations, prior):
    alpha = base * prior
    beta = prior

    for stats, field, weight in observations:
        n = stats.get("n", 0)

        if n:
            alpha += stats[field] * n * weight
            beta += n * weight

    return alpha, beta


def predictive_distribution(alpha, beta):
    p = beta / (beta + 1.0)
    q = 1.0 / (beta + 1.0)

    values = [
        math.exp(alpha * math.log(p))
    ]

    expected = alpha / beta

    for k in range(1, 1001):
        values.append(
            values[-1]
            * (alpha + k - 1)
            / k
            * q
        )

        if (
            k > expected
            and 1 - math.fsum(values) <= 1e-12
        ):
            break
    else:
        raise ValueError(
            "ODIN distribution did not converge"
        )

    total = math.fsum(values)

    return [v / total for v in values]


def calculate(features, parameters=None):
    params = parameters or {}

    prior = float(
        params.get("prior_strength", 7.0)
    )

    venue_weight = float(
        params.get("venue_weight", 0.7)
    )

    if not (
        math.isfinite(prior)
        and prior > 0
        and 0 <= venue_weight <= 1
    ):
        raise ValueError("Invalid ODIN parameters")

    league = features["league"]

    if not league.get("n"):
        raise ValueError("No league history")

    lh = max(league["home_mean"], 0.05)
    la = max(league["away_mean"], 0.05)

    home = features["home"]["15"]
    away = features["away"]["15"]

    hv = features["home_venue"]["10"]
    av = features["away_venue"]["10"]

    general_weight = 1 - venue_weight

    ha, hb = posterior(
        lh,
        [
            (home, "gf", general_weight),
            (away, "ga", general_weight),
            (hv, "gf", venue_weight),
            (av, "ga", venue_weight),
        ],
        prior,
    )

    aa, ab = posterior(
        la,
        [
            (away, "gf", general_weight),
            (home, "ga", general_weight),
            (av, "gf", venue_weight),
            (hv, "ga", venue_weight),
        ],
        prior,
    )

    home_probs = predictive_distribution(
        ha, hb
    )

    away_probs = predictive_distribution(
        aa, ab
    )

    distribution = {
        (h, a): hp * ap
        for h, hp in enumerate(home_probs)
        for a, ap in enumerate(away_probs)
    }

    prediction = build_prediction(
        NAME, distribution
    )

    prediction["model_version"] = VERSION

    prediction["diagnostics"] = {
        "home_posterior_mean": ha / hb,
        "away_posterior_mean": aa / ab,
        "home_uncertainty": (
            math.sqrt(ha) / hb
        ),
        "away_uncertainty": (
            math.sqrt(aa) / ab
        ),
        "home_alpha": ha,
        "home_beta": hb,
        "away_alpha": aa,
        "away_beta": ab,
        "league_matches": league["n"],
        "warnings": features["warnings"],
        "parameters": {
            "prior_strength": prior,
            "venue_weight": venue_weight,
        },
    }

    return prediction
