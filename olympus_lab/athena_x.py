"""ATHENA X - Relative team strength engine."""

import math

from .math_core import (
    independent_poisson,
    build_prediction,
)

NAME = "ATHENA X"
VERSION = "1.0.0"


def relative_strength(stats, field, baseline, prior):
    n = stats.get("n", 0)

    if n == 0:
        return 1.0

    rate = (
        stats[field] * n + baseline * prior
    ) / (n + prior)

    return rate / baseline


def calculate(features, parameters=None):
    params = parameters or {}

    prior = float(
        params.get("prior_strength", 8.0)
    )

    venue_weight = float(
        params.get("venue_weight", 0.65)
    )

    form_weight = float(
        params.get("form_weight", 0.25)
    )

    if not (
        math.isfinite(prior)
        and prior > 0
        and 0 <= venue_weight <= 1
        and 0 <= form_weight <= 1
    ):
        raise ValueError("Invalid ATHENA parameters")

    league = features["league"]

    if not league.get("n"):
        raise ValueError("No league history")

    lh = max(league["home_mean"], 0.05)
    la = max(league["away_mean"], 0.05)
    overall = (lh + la) / 2

    def strength(team, venue, field, base):
        long_term = relative_strength(
            team["15"], field, overall, prior
        )

        recent = relative_strength(
            team["5"], field, overall, prior
        )

        location = relative_strength(
            venue["15"], field, base, prior
        )

        general = (
            (1 - form_weight) * long_term
            + form_weight * recent
        )

        return (
            (1 - venue_weight) * general
            + venue_weight * location
        )

    ha = strength(
        features["home"],
        features["home_venue"],
        "gf", lh,
    )

    hd = strength(
        features["home"],
        features["home_venue"],
        "ga", la,
    )

    aa = strength(
        features["away"],
        features["away_venue"],
        "gf", la,
    )

    ad = strength(
        features["away"],
        features["away_venue"],
        "ga", lh,
    )

    home_mean = lh * ha * ad
    away_mean = la * aa * hd

    distribution = independent_poisson(
        home_mean, away_mean
    )

    prediction = build_prediction(
        NAME, distribution
    )

    prediction["model_version"] = VERSION

    prediction["diagnostics"] = {
        "home_attack_strength": ha,
        "home_defensive_weakness": hd,
        "away_attack_strength": aa,
        "away_defensive_weakness": ad,
        "league_home_mean": lh,
        "league_away_mean": la,
        "xg_connected": False,
        "warnings": features["warnings"],
        "parameters": {
            "prior_strength": prior,
            "venue_weight": venue_weight,
            "form_weight": form_weight,
        },
    }

    return prediction
