"""APOLLO X - Adaptive goal distribution engine."""

import math

from .math_core import (
    poisson,
    normalize_distribution,
    build_prediction,
)

NAME = "APOLLO X"
VERSION = "1.0.0"


def negative_binomial(mean, dispersion):
    if mean <= 0:
        return [1.0]

    if dispersion <= 0.000001:
        return poisson(mean)

    r = 1.0 / dispersion
    p = r / (r + mean)

    values = [math.exp(r * math.log(p))]

    for k in range(1, 1001):
        values.append(
            values[-1]
            * (k - 1 + r)
            / k
            * (1 - p)
        )

        if k > mean and (
            1 - math.fsum(values) <= 1e-12
        ):
            break
    else:
        raise ValueError(
            "APOLLO distribution did not converge"
        )

    total = math.fsum(values)

    return [v / total for v in values]


def smoothed(stats, field, baseline, prior):
    n = stats.get("n", 0)

    if not n:
        return baseline

    return (
        n * stats[field] + prior * baseline
    ) / (n + prior)


def calculate(features, parameters=None):
    params = parameters or {}

    prior = float(
        params.get("prior_strength", 6.0)
    )

    variance_weight = float(
        params.get("variance_weight", 0.5)
    )

    if not (
        math.isfinite(prior)
        and prior > 0
        and 0 <= variance_weight <= 1
    ):
        raise ValueError("Invalid APOLLO parameters")

    league = features["league"]

    if not league.get("n"):
        raise ValueError("No league history")

    lh = max(league["home_mean"], 0.05)
    la = max(league["away_mean"], 0.05)

    home = features["home"]["15"]
    away = features["away"]["15"]

    hv = features["home_venue"]["10"]
    av = features["away_venue"]["10"]

    base_total = lh + la

    ht = smoothed(
        home, "total", base_total, prior
    )

    at = smoothed(
        away, "total", base_total, prior
    )

    hvt = smoothed(
        hv, "total", base_total, prior
    )

    avt = smoothed(
        av, "total", base_total, prior
    )

    total_mean = (
        ht + at + hvt + avt
    ) / 4.0

    home_rate = (
        smoothed(hv, "gf", lh, prior)
        + smoothed(av, "ga", lh, prior)
    ) / 2.0

    away_rate = (
        smoothed(av, "gf", la, prior)
        + smoothed(hv, "ga", la, prior)
    ) / 2.0

    home_share = home_rate / (
        home_rate + away_rate
    )

    league_variance = league[
        "total_variance"
    ]

    hv_total = smoothed(
        home,
        "variance_total",
        league_variance,
        prior,
    )

    av_total = smoothed(
        away,
        "variance_total",
        league_variance,
        prior,
    )

    observed_variance = (
        (1 - variance_weight)
        * league_variance
        + variance_weight
        * (hv_total + av_total) / 2
    )

    dispersion = max(
        0.0,
        (observed_variance - total_mean)
        / max(total_mean ** 2, 1e-9),
    )

    dispersion = min(dispersion, 2.0)

    totals = negative_binomial(
        total_mean, dispersion
    )

    distribution = {}

    for total, probability in enumerate(totals):
        for h in range(total + 1):
            a = total - h

            split = (
                math.comb(total, h)
                * home_share ** h
                * (1 - home_share) ** a
            )

            distribution[(h, a)] = (
                probability * split
            )

    distribution = normalize_distribution(
        distribution
    )

    prediction = build_prediction(
        NAME, distribution
    )

    prediction["model_version"] = VERSION

    prediction["diagnostics"] = {
        "total_goal_mean": total_mean,
        "observed_variance": observed_variance,
        "dispersion": dispersion,
        "home_goal_share": home_share,
        "distribution_type": (
            "NEGATIVE_BINOMIAL"
            if dispersion > 0.000001
            else "POISSON"
        ),
        "warnings": features["warnings"],
        "parameters": {
            "prior_strength": prior,
            "variance_weight": variance_weight,
        },
    }

    return prediction
