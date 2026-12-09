"""ZEUS X - Statistical probability engine."""

import math

from .math_core import (
    independent_poisson,
    build_prediction,
)

NAME = "ZEUS X"
VERSION = "1.0.0"


def shrink(value, n, baseline, strength):
    return (
        value * n + baseline * strength
    ) / (n + strength)


def team_rate(stats, field, baseline, strength):
    n = stats.get("n", 0)

    if not n:
        return baseline

    return shrink(
        stats[field],
        n,
        baseline,
        strength,
    )


def calculate(features, parameters=None):
    params = parameters or {}

    strength = float(
        params.get("prior_strength", 5.0)
    )

    venue_weight = float(
        params.get("venue_weight", 0.55)
    )

    attack_weight = float(
        params.get("attack_weight", 0.50)
    )

    if not (
        math.isfinite(strength)
        and strength > 0
        and 0 <= venue_weight <= 1
        and 0 <= attack_weight <= 1
    ):
        raise ValueError("Invalid ZEUS parameters")

    league = features["league"]

    if not league.get("n"):
        raise ValueError("No league history")

    lh = max(league["home_mean"], 0.05)
    la = max(league["away_mean"], 0.05)
    overall = (lh + la) / 2

    home = features["home"]["10"]
    away = features["away"]["10"]

    hv = features["home_venue"]["10"]
    av = features["away_venue"]["10"]

    def combined(general, venue, field, base):
        general_rate = team_rate(
            general, field, overall, strength
        )

        venue_rate = team_rate(
            venue, field, base, strength
        )

        return (
            (1 - venue_weight)
            * general_rate * base / overall
            + venue_weight * venue_rate
        )

    home_attack = combined(
        home, hv, "weighted_gf", lh
    )

    away_defence = combined(
        away, av, "weighted_ga", lh
    )

    away_attack = combined(
        away, av, "weighted_gf", la
    )

    home_defence = combined(
        home, hv, "weighted_ga", la
    )

    home_mean = (
        home_attack ** attack_weight
        * away_defence ** (1 - attack_weight)
    )

    away_mean = (
        away_attack ** attack_weight
        * home_defence ** (1 - attack_weight)
    )

    distribution = independent_poisson(
        home_mean,
        away_mean,
    )

    prediction = build_prediction(
        NAME, distribution
    )

    prediction["model_version"] = VERSION

    prediction["diagnostics"] = {
        "home_attack": home_attack,
        "away_attack": away_attack,
        "home_defence": home_defence,
        "away_defence": away_defence,
        "league_matches": league["n"],
        "home_sample": home.get("n", 0),
        "away_sample": away.get("n", 0),
        "warnings": features["warnings"],
        "parameters": {
            "prior_strength": strength,
            "venue_weight": venue_weight,
            "attack_weight": attack_weight,
        },
    }

    return prediction
