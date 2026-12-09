
"""OLYMPUS LAB 2.0 - Chronological decision backtest."""

from collections import defaultdict
from datetime import datetime, timezone

from .config import ENGINES, GOAL_LINES
from .engine_manager import run_match
from .decision_engine import evaluate_prediction


VERSION = "1.1.0"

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
    }


def update_metrics(metrics, probability, actual):
    metrics["tested"] += 1

    if actual:
        metrics["correct"] += 1
    else:
        metrics["wrong"] += 1

    metrics["brier_sum"] += (
        probability - int(actual)
    ) ** 2


def finalize(metrics):
    n = metrics["tested"]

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
            round(metrics["brier_sum"] / n, 6)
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
            str(weight): {
                "overall": new_metrics(),
                "categories": {
                    str(line): new_metrics()
                    for line in GOAL_LINES
                },
            }
            for weight in TEST_WEIGHTS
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
                )

                candidates = decision["candidates"]

                if not candidates:
                    raise ValueError(
                        "NO_CANDIDATES"
                    )

                score = tuple(
                    prediction["score"]
                )

                alternatives = {}

                for weight in TEST_WEIGHTS:
                    alternative = evaluate_prediction(
                        prediction,
                        baseline,
                        parameters={
                            "probability_weight": weight,
                        },
                    )

                    options = alternative["candidates"]

                    if not options:
                        raise ValueError(
                            "NO_WEIGHT_CANDIDATES"
                        )

                    alternatives[str(weight)] = options[0]

                target = engines[engine]

                target["matches"] += 1

                match_scores[engine] = score

                if score == actual:
                    target["score_correct"] += 1

                for weight, chosen in alternatives.items():
                    chosen_line = chosen["line"]

                    probability = chosen[
                        "adjusted_probability"
                    ]

                    success = total_goals > chosen_line

                    trial = target["weight_tests"][weight]

                    update_metrics(
                        trial["overall"],
                        probability,
                        success,
                    )

                    update_metrics(
                        trial["categories"][
                            str(chosen_line)
                        ],
                        probability,
                        success,
                    )

                for candidate in candidates:
                    line = candidate["line"]
                    key = str(line)

                    probability = candidate[
                        "probability"
                    ]

                    update_metrics(
                        target["categories"][key],
                        probability,
                        total_goals > line,
                    )

                    if line == 2.5:
                        update_metrics(
                            target["reference_2_5"],
                            probability,
                            total_goals > 2.5,
                        )

                choice = candidates[0]

                line = choice["line"]

                probability = choice[
                    "adjusted_probability"
                ]

                success = total_goals > line

                match_choices[engine] = line

                update_metrics(
                    target["decision"],
                    probability,
                    success,
                )

                update_metrics(
                    target["selected_categories"][
                        str(line)
                    ],
                    probability,
                    success,
                )

                update_metrics(
                    target["leagues"][league],
                    probability,
                    success,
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

    summary = {}

    for engine, target in engines.items():
        n = target["matches"]

        summary[engine] = {
            "weight_tests": {
                weight: {
                    "overall": finalize(
                        trial["overall"]
                    ),
                    "categories": {
                        line: finalize(metrics)
                        for line, metrics
                        in trial["categories"].items()
                    },
                }
                for weight, trial
                in target["weight_tests"].items()
            },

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
        "unanimous_decisions": unanimous_decisions,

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

        "tested_weights": list(TEST_WEIGHTS),
        "engines": summary,
        "error_count": len(errors),
        "errors": errors[:200],

        "production_ready": False,
        "archive_modified": False,
        "automatic_promotion": False,
    }
