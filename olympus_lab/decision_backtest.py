"""OLYMPUS LAB - Mathematical decision comparison."""

from collections import defaultdict
from datetime import datetime, timezone

from .config import ENGINES, GOAL_LINES
from .engine_manager import run_match
from .decision_engine import (
    DECISION_METHODS,
    evaluate_prediction,
    compare_methods,
)

VERSION = "2.0.0"

TEST_WEIGHTS = (
    0.00,
    0.25,
    0.50,
    0.75,
    1.00,
)


def new_metrics():
    return {
        "tested": 0,
        "correct": 0,
        "wrong": 0,
        "brier_sum": 0.0,
        "baseline_brier_sum": 0.0,
        "probability_sum": 0.0,
        "baseline_sum": 0.0,
    }


def update_metrics(
    metrics,
    probability,
    actual,
    baseline,
):
    actual = int(actual)

    metrics["tested"] += 1
    metrics["correct"] += actual
    metrics["wrong"] += 1 - actual

    metrics["brier_sum"] += (
        probability - actual
    ) ** 2

    metrics["baseline_brier_sum"] += (
        baseline - actual
    ) ** 2

    metrics["probability_sum"] += probability
    metrics["baseline_sum"] += baseline


def finalize(metrics):
    n = metrics["tested"]

    baseline_loss = metrics[
        "baseline_brier_sum"
    ]

    model_loss = metrics["brier_sum"]

    return {
        "tested": n,
        "correct": metrics["correct"],
        "wrong": metrics["wrong"],

        "accuracy": (
            round(
                100 * metrics["correct"] / n, 2
            )
            if n else None
        ),

        "brier": (
            round(model_loss / n, 6)
            if n else None
        ),

        "baseline_brier": (
            round(baseline_loss / n, 6)
            if n else None
        ),

        "brier_skill": (
            round(
                1 - model_loss / baseline_loss,
                6,
            )
            if baseline_loss > 0 else None
        ),

        "average_probability": (
            round(
                metrics["probability_sum"] / n,
                6,
            )
            if n else None
        ),

        "average_baseline": (
            round(
                metrics["baseline_sum"] / n,
                6,
            )
            if n else None
        ),
    }


def build_baseline(history):
    n = len(history)

    if not n:
        return {}

    return {
        str(line): sum(
            (
                row["home_goals"]
                + row["away_goals"]
            ) > line
            for row in history
        ) / n
        for line in GOAL_LINES
    }


def new_trial():
    return {
        "overall": new_metrics(),

        "categories": {
            str(line): new_metrics()
            for line in GOAL_LINES
        },

        "positive_advantage": 0,

        "leagues": defaultdict(new_metrics),
    }


def record_trial(
    trial,
    choice,
    total_goals,
    league,
):
    line = choice["line"]

    probability = choice.get(
        "adjusted_probability",
        choice.get("probability"),
    )

    baseline = choice["league_baseline"]

    actual = total_goals > line

    if probability > baseline:
        trial["positive_advantage"] += 1

    update_metrics(
        trial["overall"],
        probability,
        actual,
        baseline,
    )

    update_metrics(
        trial["categories"][str(line)],
        probability,
        actual,
        baseline,
    )

    update_metrics(
        trial["leagues"][league],
        probability,
        actual,
        baseline,
    )


def finalize_trial(trial):
    return {
        "overall": finalize(
            trial["overall"]
        ),

        "categories": {
            line: finalize(metrics)
            for line, metrics
            in trial["categories"].items()
        },

        "positive_advantage": trial[
            "positive_advantage"
        ],

        "league_performance": {
            league: finalize(metrics)
            for league, metrics
            in trial["leagues"].items()
        },

        "higher_goal_selections": sum(
            metrics["tested"]
            for line, metrics
            in trial["categories"].items()
            if float(line) >= 2.5
        ),
    }


def new_engine():
    return {
        "matches": 0,
        "score_correct": 0,

        "decision": new_metrics(),
        "reference_2_5": new_metrics(),

        "categories": {
            str(line): new_metrics()
            for line in GOAL_LINES
        },

        "selected_categories": {
            str(line): new_metrics()
            for line in GOAL_LINES
        },

        "weight_tests": {
            str(weight): new_trial()
            for weight in TEST_WEIGHTS
        },

        "method_tests": {
            method: new_trial()
            for method in DECISION_METHODS
        },

        "leagues": defaultdict(new_metrics),
    }


def run_decision_backtest(
    history,
    min_history=30,
    max_matches=None,
):
    ordered = sorted(
        history,
        key=lambda row: (
            row["date"], row["id"]
        ),
    )

    past_by_league = defaultdict(list)

    engines = {
        engine: new_engine()
        for engine in ENGINES
    }

    method_agreement = {
        method: {
            "common": 0,
            "unanimous": 0,
        }
        for method in DECISION_METHODS
    }

    tested = 0
    skipped = 0
    common_matches = 0
    unanimous_scores = 0
    unanimous_decisions = 0

    errors = []

    for match in ordered:
        league = match["league"]

        past = [
            row
            for row in past_by_league[league]
            if row["date"] < match["date"]
        ]

        past_by_league[league].append(match)

        if len(past) < min_history:
            skipped += 1
            continue

        if (
            max_matches is not None
            and tested >= max_matches
        ):
            break

        tested += 1

        actual = (
            match["home_goals"],
            match["away_goals"],
        )

        total_goals = sum(actual)

        fixture = {
            **match,
            "home_goals": None,
            "away_goals": None,
            "status": "SCHEDULED",
        }

        baseline = build_baseline(past)

        try:
            output = run_match(
                past,
                fixture,
            )

            predictions = output["predictions"]

        except Exception as error:
            errors.append({
                "match_id": match["id"],
                "error": str(error),
            })
            continue

        match_scores = {}
        match_choices = {}

        method_choices = {
            method: {}
            for method in DECISION_METHODS
        }

        for engine in ENGINES:
            try:
                if engine not in predictions:
                    raise ValueError(
                        "MISSING_PREDICTION"
                    )

                prediction = {
                    **predictions[engine],
                    "engine": engine,
                }

                decision = evaluate_prediction(
                    prediction,
                    baseline,
                    parameters={
                        "decision_method": "LEGACY",
                    },
                )

                candidates = decision["candidates"]

                if not candidates:
                    raise ValueError(
                        "NO_CANDIDATES"
                    )

                score = tuple(
                    prediction["score"]
                )

                comparisons = compare_methods(
                    candidates
                )

                alternatives = {}

                for weight in TEST_WEIGHTS:
                    ranked = sorted(
                        candidates,
                        key=lambda row: (
                            -(
                                weight
                                * row["adjusted_probability"]
                                + (1 - weight)
                                * row["baseline_advantage"]
                            ),
                            -row["adjusted_probability"],
                            row["line"],
                        ),
                    )

                    alternatives[str(weight)] = (
                        ranked[0]
                    )

                if any(
                    comparisons.get(method) is None
                    for method in DECISION_METHODS
                ):
                    raise ValueError(
                        "INCOMPLETE_METHOD_COMPARISON"
                    )

                target = engines[engine]

                target["matches"] += 1

                match_scores[engine] = score

                if score == actual:
                    target["score_correct"] += 1

                for weight, chosen in (
                    alternatives.items()
                ):
                    record_trial(
                        target["weight_tests"][weight],
                        chosen,
                        total_goals,
                        league,
                    )

                for method, chosen in (
                    comparisons.items()
                ):
                    record_trial(
                        target["method_tests"][method],
                        chosen,
                        total_goals,
                        league,
                    )

                    method_choices[method][engine] = (
                        chosen["line"]
                    )

                for candidate in candidates:
                    line = candidate["line"]
                    key = str(line)

                    probability = candidate[
                        "probability"
                    ]

                    reference = candidate[
                        "league_baseline"
                    ]

                    update_metrics(
                        target["categories"][key],
                        probability,
                        total_goals > line,
                        reference,
                    )

                    if line == 2.5:
                        update_metrics(
                            target["reference_2_5"],
                            probability,
                            total_goals > 2.5,
                            reference,
                        )

                choice = candidates[0]

                line = choice["line"]

                probability = choice[
                    "adjusted_probability"
                ]

                reference = choice[
                    "league_baseline"
                ]

                success = total_goals > line

                match_choices[engine] = line

                update_metrics(
                    target["decision"],
                    probability,
                    success,
                    reference,
                )

                update_metrics(
                    target["selected_categories"][
                        str(line)
                    ],
                    probability,
                    success,
                    reference,
                )

                update_metrics(
                    target["leagues"][league],
                    probability,
                    success,
                    reference,
                )

            except Exception as error:
                errors.append({
                    "match_id": match["id"],
                    "engine": engine,
                    "error": str(error),
                })
                continue

        if len(match_choices) == len(ENGINES):
            common_matches += 1

            if len(set(match_scores.values())) == 1:
                unanimous_scores += 1

            if len(set(match_choices.values())) == 1:
                unanimous_decisions += 1

        for method, choices in (
            method_choices.items()
        ):
            if len(choices) != len(ENGINES):
                continue

            method_agreement[method]["common"] += 1

            if len(set(choices.values())) == 1:
                method_agreement[method][
                    "unanimous"
                ] += 1

    summary = {}

    for engine, target in engines.items():
        n = target["matches"]

        summary[engine] = {
            "matches": n,

            "coverage": (
                round(100 * n / tested, 2)
                if tested else None
            ),

            "score_correct": target[
                "score_correct"
            ],

            "score_accuracy": (
                round(
                    100 * target["score_correct"] / n,
                    2,
                )
                if n else None
            ),

            "experimental_decision": finalize(
                target["decision"]
            ),

            "reference_2_5": finalize(
                target["reference_2_5"]
            ),

            "weight_tests": {
                weight: finalize_trial(trial)
                for weight, trial
                in target["weight_tests"].items()
            },

            "method_tests": {
                method: finalize_trial(trial)
                for method, trial
                in target["method_tests"].items()
            },

            "all_goal_categories": {
                key: finalize(value)
                for key, value
                in target["categories"].items()
            },

            "selected_goal_categories": {
                key: finalize(value)
                for key, value
                in target[
                    "selected_categories"
                ].items()
            },

            "league_performance": {
                league: finalize(value)
                for league, value
                in target["leagues"].items()
            },
        }

    agreement = {}

    for method, counts in (
        method_agreement.items()
    ):
        n = counts["common"]

        agreement[method] = {
            "common_matches": n,

            "unanimous_matches": counts[
                "unanimous"
            ],

            "agreement_rate": (
                round(
                    100 * counts["unanimous"] / n,
                    2,
                )
                if n else None
            ),
        }

    return {
        "center": "OLYMPUS DECISION BACKTEST",
        "version": VERSION,

        "generated_at": datetime.now(
            timezone.utc
        ).isoformat(),

        "mode": "CHRONOLOGICAL_PILOT",

        "status": (
            "INSUFFICIENT_HISTORY"
            if not tested
            else "WARNING"
            if errors
            else "TEST_COMPLETED"
        ),

        "tested_matches": tested,
        "warmup_skipped": skipped,
        "common_matches": common_matches,

        "unanimous_scores": unanimous_scores,

        "unanimous_decisions": (
            unanimous_decisions
        ),

        "score_agreement_rate": (
            round(
                100 * unanimous_scores
                / common_matches, 2
            )
            if common_matches else None
        ),

        "decision_agreement_rate": (
            round(
                100 * unanimous_decisions
                / common_matches, 2
            )
            if common_matches else None
        ),

        "method_agreement": agreement,

        "tested_weights": list(TEST_WEIGHTS),

        "tested_methods": list(
            DECISION_METHODS
        ),

        "engines": summary,
        "error_count": len(errors),
        "errors": errors[:200],

        "production_ready": False,
        "archive_modified": False,
        "automatic_promotion": False,
    }
