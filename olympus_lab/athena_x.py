"""ATHENA X - Relative team strength and xG engine."""

import math

from .math_core import (
    independent_poisson,
    build_prediction,
)

NAME = "ATHENA X"
VERSION = "1.1.0"


def relative_strength(stats, field, baseline, prior):
    n = stats.get("n", 0)

    if n == 0:
        return 1.0

    rate = (
        stats[field] * n + baseline * prior
    ) / (n + prior)

    return rate / baseline


def xg_adjustment(features, home_mean, away_mean, weight):
    external = features.get("external_data", {})

    diagnostics = {
        "xg_connected": False,
        "xg_weight": 0.0,
        "xg_status": "UNAVAILABLE",
    }

    if not external.get("xg_available"):
        return home_mean, away_mean, diagnostics

    home = external.get("home_xg")
    away = external.get("away_xg")

    if not home or not away:
        return home_mean, away_mean, diagnostics

    try:
        sample = min(home["n"], away["n"])
        age = max(
            home["age_days"],
            away["age_days"],
        )

        values = [
            home["xg"], home["xga"],
            away["xg"], away["xga"],
        ]

        if not all(
            math.isfinite(v) and v >= 0
            for v in values
        ):
            raise ValueError("Invalid xG values")

        if sample <= 0 or age < 0:
            raise ValueError("Invalid xG sample")

        reliability = (
            sample / (sample + 5)
        ) * math.exp(-age / 60)

        effective_weight = weight * reliability

        home_xg = (
            home["xg"] + away["xga"]
        ) / 2

        away_xg = (
            away["xg"] + home["xga"]
        ) / 2

        adjusted_home = (
            (1 - effective_weight) * home_mean
            + effective_weight * home_xg
        )

        adjusted_away = (
            (1 - effective_weight) * away_mean
            + effective_weight * away_xg
        )

        diagnostics.update({
            "xg_connected": effective_weight > 0,
            "xg_status": "USED",
            "xg_weight": effective_weight,
            "xg_sample": sample,
            "xg_age_days": age,
            "home_xg_estimate": home_xg,
            "away_xg_estimate": away_xg,
            "original_home_mean": home_mean,
            "original_away_mean": away_mean,
            "adjusted_home_mean": adjusted_home,
            "adjusted_away_mean": adjusted_away,
        })

        return adjusted_home, adjusted_away, diagnostics

    except (KeyError, TypeError, ValueError):
        diagnostics["xg_status"] = "INVALID_DATA"

        return home_mean, away_mean, diagnostics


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

    xg_weight = float(
        params.get("xg_weight", 0.40)
    )

    if not (
        math.isfinite(prior)
        and prior > 0
        and 0 <= venue_weight <= 1
        and 0 <= form_weight <= 1
        and 0 <= xg_weight <= 1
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

    home_mean, away_mean, xg_info = xg_adjustment(
        features,
        home_mean,
        away_mean,
        xg_weight,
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
        "home_attack_strength": ha,
        "home_defensive_weakness": hd,
        "away_attack_strength": aa,
        "away_defensive_weakness": ad,
        "league_home_mean": lh,
        "league_away_mean": la,
        "warnings": features["warnings"],
        "parameters": {
            "prior_strength": prior,
            "venue_weight": venue_weight,
            "form_weight": form_weight,
            "xg_weight": xg_weight,
        },
        **xg_info,
    }

    return prediction
