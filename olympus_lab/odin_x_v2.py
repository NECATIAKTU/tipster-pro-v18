"""ODIN X V2 - Empirical hierarchical Bayesian challenger."""

import math

from collections import defaultdict

from . import odin_x

from .math_core import (
    build_prediction,
    normalize_distribution,
)


NAME = "ODIN X"
VERSION = "2.0.0"

MIN_HISTORY = 30
MIN_EXPECTATION = 0.05
EPSILON = 1e-12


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


def new_team():
    return {
        "home": {
            "n": 0,
            "gf": 0.0,
            "ga": 0.0,
        },
        "away": {
            "n": 0,
            "gf": 0.0,
            "ga": 0.0,
        },
    }


def update_team(
    team,
    venue,
    gf,
    ga,
):
    target = team[venue]

    target["n"] += 1
    target["gf"] += gf
    target["ga"] += ga


def build_hierarchy(history):
    teams = defaultdict(new_team)

    home_goals = 0.0
    away_goals = 0.0

    for row in history:
        hg = row["home_goals"]
        ag = row["away_goals"]

        home_goals += hg
        away_goals += ag

        update_team(
            teams[row["home_key"]],
            "home",
            hg,
            ag,
        )

        update_team(
            teams[row["away_key"]],
            "away",
            ag,
            hg,
        )

    n = len(history)

    lh = max(
        home_goals / max(n, 1),
        MIN_EXPECTATION,
    )

    la = max(
        away_goals / max(n, 1),
        MIN_EXPECTATION,
    )

    return {
        "teams": teams,
        "home_mean": lh,
        "away_mean": la,
        "matches": n,
    }


def estimate_prior(
    teams,
    venue,
    field,
    baseline,
):
    samples = []

    for team in teams.values():
        record = team[venue]

        n = record["n"]

        if n < 3:
            continue

        rate = record[field] / n

        samples.append(
            (rate, n)
        )

    if len(samples) < 4:
        return 10.0

    weight_sum = sum(
        n for _, n in samples
    )

    variance = sum(
        n * (rate - baseline) ** 2
        for rate, n in samples
    ) / weight_sum

    sampling_noise = (
        baseline * len(samples)
        / weight_sum
    )

    between_team_variance = max(
        variance - sampling_noise,
        0.01,
    )

    strength = (
        baseline
        / between_team_variance
    )

    return max(
        2.0,
        min(50.0, strength),
    )


def gamma_posterior(
    record,
    field,
    baseline,
    prior_strength,
):
    alpha = (
        baseline * prior_strength
        + record[field]
    )

    beta = (
        prior_strength
        + record["n"]
    )

    return {
        "alpha": alpha,
        "beta": beta,
        "mean": alpha / beta,
        "variance": alpha / beta ** 2,
        "sample": record["n"],
    }


def team_posteriors(hierarchy):
    teams = hierarchy["teams"]

    lh = hierarchy["home_mean"]
    la = hierarchy["away_mean"]

    priors = {
        "home_attack": estimate_prior(
            teams,
            "home",
            "gf",
            lh,
        ),

        "away_attack": estimate_prior(
            teams,
            "away",
            "gf",
            la,
        ),

        "home_defence": estimate_prior(
            teams,
            "home",
            "ga",
            la,
        ),

        "away_defence": estimate_prior(
            teams,
            "away",
            "ga",
            lh,
        ),
    }

    return priors


def combine_posteriors(
    attack,
    defence,
    baseline,
):
    attack_mean = attack["mean"]
    defence_mean = defence["mean"]

    attack_variance = attack["variance"]
    defence_variance = defence["variance"]

    expected = (
        attack_mean
        * defence_mean
        / baseline
    )

    variance = (
        attack_variance
        * defence_variance

        + attack_variance
        * defence_mean ** 2

        + defence_variance
        * attack_mean ** 2

    ) / baseline ** 2

    expected = max(
        expected,
        MIN_EXPECTATION,
    )

    variance = max(
        variance,
        EPSILON,
    )

    alpha = (
        expected ** 2
        / variance
    )

    beta = (
        expected
        / variance
    )

    return {
        "alpha": alpha,
        "beta": beta,
        "mean": expected,
        "variance": variance,
        "uncertainty": math.sqrt(
            variance
        ),
    }


def predictive_probabilities(
    posterior,
):
    alpha = posterior["alpha"]
    beta = posterior["beta"]

    if not (
        math.isfinite(alpha)
        and math.isfinite(beta)
        and alpha > 0
        and beta > 0
    ):
        raise ValueError(
            "Invalid ODIN posterior"
        )

    log_p0 = (
        -alpha * math.log1p(
            1.0 / beta
        )
    )

    values = [
        math.exp(log_p0)
    ]

    q = 1.0 / (beta + 1.0)

    cumulative = values[0]

    for k in range(1, 2001):
        probability = (
            values[-1]
            * (alpha + k - 1)
            / k
            * q
        )

        values.append(
            probability
        )

        cumulative += probability

        if (
            k > posterior["mean"]
            and 1.0 - cumulative <= EPSILON
        ):
            break

    else:
        raise ValueError(
            "ODIN predictive distribution "
            "did not converge"
        )

    total = math.fsum(values)

    if total <= 0:
        raise ValueError(
            "Invalid probability mass"
        )

    return [
        probability / total
        for probability in values
    ]


def fallback_prediction(
    features,
    parameters,
    status,
    sample=0,
):
    prediction = odin_x.calculate(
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

    hierarchy = build_hierarchy(
        past
    )

    priors = team_posteriors(
        hierarchy
    )

    teams = hierarchy["teams"]

    lh = hierarchy["home_mean"]
    la = hierarchy["away_mean"]

    home = teams.get(
        fixture["home_key"],
        new_team(),
    )

    away = teams.get(
        fixture["away_key"],
        new_team(),
    )

    home_attack = gamma_posterior(
        home["home"],
        "gf",
        lh,
        priors["home_attack"],
    )

    away_defence = gamma_posterior(
        away["away"],
        "ga",
        lh,
        priors["away_defence"],
    )

    away_attack = gamma_posterior(
        away["away"],
        "gf",
        la,
        priors["away_attack"],
    )

    home_defence = gamma_posterior(
        home["home"],
        "ga",
        la,
        priors["home_defence"],
    )

    home_posterior = combine_posteriors(
        home_attack,
        away_defence,
        lh,
    )

    away_posterior = combine_posteriors(
        away_attack,
        home_defence,
        la,
    )

    home_probs = predictive_probabilities(
        home_posterior
    )

    away_probs = predictive_probabilities(
        away_posterior
    )

    distribution = {
        (h, a): hp * ap
        for h, hp in enumerate(home_probs)
        for a, ap in enumerate(away_probs)
    }

    distribution = normalize_distribution(
        distribution
    )

    prediction = build_prediction(
        NAME,
        distribution,
    )

    prediction["model_version"] = VERSION

    prediction["diagnostics"] = {
        "mathematical_family":
            "EMPIRICAL_HIERARCHICAL_BAYES",

        "candidate_version": VERSION,
        "candidate_only": True,

        "training_status": "FITTED",
        "training_sample": len(past),

        "league_home_mean": lh,
        "league_away_mean": la,

        "learned_prior_strengths":
            priors,

        "home_attack_posterior":
            home_attack,

        "away_attack_posterior":
            away_attack,

        "home_defence_posterior":
            home_defence,

        "away_defence_posterior":
            away_defence,

        "home_posterior":
            home_posterior,

        "away_posterior":
            away_posterior,

        "home_uncertainty":
            home_posterior["uncertainty"],

        "away_uncertainty":
            away_posterior["uncertainty"],

        "teams_in_hierarchy":
            len(teams),

        "fallback_used": False,
        "chronological_training": True,
        "same_day_leakage_protected": True,
        "automatic_promotion": False,
        "production_ready": False,

        "warnings": features["warnings"],
    }

    return prediction
