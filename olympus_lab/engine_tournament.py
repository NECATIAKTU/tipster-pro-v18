"""OLYMPUS LAB - V1 versus V2 engine tournament."""

import json
import math

from collections import defaultdict
from datetime import datetime, timezone

from .config import ENGINES, GOAL_LINES
from .data_loader import load_data
from .engine_manager import run_match
from .health import check_prediction
from .champion_challenger import compare_models

from . import (
    zeus_x_v2,
    athena_x_v2,
    apollo_x_v2,
    odin_x_v2,
    hades_x_v2,
    chaos_x_v2,
)


VERSION = "1.0.0"

MIN_HISTORY = 30

CANDIDATES = {
    "ZEUS X": zeus_x_v2,
    "ATHENA X": athena_x_v2,
    "APOLLO X": apollo_x_v2,
    "ODIN X": odin_x_v2,
    "HADES X": hades_x_v2,
}


def new_goal_metrics():
    return {
        "matches": 0,
        "actual_over": 0,
        "probability_sum": 0.0,
        "brier_sum": 0.0,
    }


def new_metrics():
    return {
        "matches": 0,
        "score_correct": 0,
        "loss_sum": 0.0,
        "score_log_loss_sum": 0.0,

        "categories": {
            str(line): new_goal_metrics()
            for line in GOAL_LINES
        },
    }


def make_record(
    prediction,
    match,
    actual,
):
    probabilities = prediction[
        "probabilities"
    ]

    total = sum(actual)

    losses = []

    for line in GOAL_LINES:
        probability = probabilities[
            str(line)
        ]

        observed = float(
            total > line
        )

        losses.append(
            (probability - observed) ** 2
        )

    distribution = prediction[
        "distribution"
    ]

    score_probability = max(
        distribution.get(
            tuple(actual), 0.0
        ),
        1e-12,
    )

    return {
        "match_id": match["id"],

        "league": match["league"],

        "date": match["date"],

        "engine": prediction["engine"],

        "model_version": prediction.get(
            "model_version"
        ),

        "actual_score": list(actual),

        "score": list(
            prediction["score"]
        ),

        "probabilities": probabilities,

        "loss": (
            math.fsum(losses)
            / len(losses)
        ),

        "score_log_loss": (
            -math.log(score_probability)
        ),

        "score_correct": (
            tuple(prediction["score"])
            == tuple(actual)
        ),

        "out_of_sample": True,

        "training_status": prediction.get(
            "diagnostics", {}
        ).get(
            "training_status"
        ),

        "fallback_used": prediction.get(
            "model_version"
        ) != "2.0.0",
    }


def update_metrics(
    metrics,
    record,
):
    metrics["matches"] += 1

    metrics["score_correct"] += int(
        record["score_correct"]
    )

    metrics["loss_sum"] += record[
        "loss"
    ]

    metrics["score_log_loss_sum"] += (
        record["score_log_loss"]
    )

    total = sum(
        record["actual_score"]
    )

    for line in GOAL_LINES:
        key = str(line)

        probability = record[
            "probabilities"
        ][key]

        actual = int(total > line)

        target = metrics[
            "categories"
        ][key]

        target["matches"] += 1

        target["actual_over"] += actual

        target["probability_sum"] += (
            probability
        )

        target["brier_sum"] += (
            probability - actual
        ) ** 2


def finalize_metrics(metrics):
    n = metrics["matches"]

    categories = {}

    for line, row in (
        metrics["categories"].items()
    ):
        sample = row["matches"]

        categories[line] = {
            "matches": sample,

            "actual_over":
                row["actual_over"],

            "actual_over_rate": (
                round(
                    100 * row["actual_over"]
                    / sample,
                    2,
                )
                if sample else None
            ),

            "average_probability": (
                round(
                    100 * row["probability_sum"]
                    / sample,
                    4,
                )
                if sample else None
            ),

            "brier": (
                round(
                    row["brier_sum"] / sample,
                    8,
                )
                if sample else None
            ),

            "calibration_gap": (
                round(
                    100 * (
                        row["probability_sum"]
                        - row["actual_over"]
                    ) / sample,
                    4,
                )
                if sample else None
            ),
        }

    return {
        "matches": n,

        "score_correct":
            metrics["score_correct"],

        "score_wrong": (
            n - metrics["score_correct"]
        ),

        "score_accuracy": (
            round(
                100 * metrics["score_correct"] / n,
                2,
            )
            if n else None
        ),

        "brier": (
            round(
                metrics["loss_sum"] / n,
                8,
            )
            if n else None
        ),

        "score_log_loss": (
            round(
                metrics["score_log_loss_sum"] / n,
                8,
            )
            if n else None
        ),

        "categories": categories,
    }


def summarize_records(records):
    metrics = new_metrics()

    for record in records:
        update_metrics(
            metrics,
            record,
        )

    return finalize_metrics(
        metrics
    )


def compare_goal_categories(
    champion,
    challenger,
):
    result = {}

    for line in GOAL_LINES:
        key = str(line)

        old_losses = []

        new_losses = []

        for old, new in zip(
            champion,
            challenger,
        ):
            actual = float(
                sum(old["actual_score"])
                > line
            )

            old_p = old[
                "probabilities"
            ][key]

            new_p = new[
                "probabilities"
            ][key]

            old_losses.append(
                (old_p - actual) ** 2
            )

            new_losses.append(
                (new_p - actual) ** 2
            )

        n = len(old_losses)

        if not n:
            result[key] = {
                "matches": 0,
                "winner": None,
            }

            continue

        old_loss = (
            math.fsum(old_losses) / n
        )

        new_loss = (
            math.fsum(new_losses) / n
        )

        improvement = (
            100 * (old_loss - new_loss)
            / max(old_loss, 1e-12)
        )

        if abs(old_loss - new_loss) < 1e-10:
            winner = "TIE"

        elif new_loss < old_loss:
            winner = "V2"

        else:
            winner = "V1"

        result[key] = {
            "matches": n,

            "v1_brier": round(
                old_loss, 8
            ),

            "v2_brier": round(
                new_loss, 8
            ),

            "improvement_pct": round(
                improvement, 4
            ),

            "winner": winner,
        }

    return result


def candidate_predictions(
    features,
    history,
    fixture,
    chaos_state,
):
    predictions = {}

    errors = {}

    for engine, model in (
        CANDIDATES.items()
    ):
        try:
            prediction = model.calculate(
                features,
                history=history,
                fixture=fixture,
            )

            if prediction["engine"] != engine:
                raise ValueError(
                    "Candidate identity mismatch"
                )

            if not check_prediction(
                prediction
            ):
                raise ValueError(
                    "Invalid candidate prediction"
                )

            predictions[engine] = prediction

        except Exception as error:
            errors[engine] = str(error)

    if len(predictions) == len(CANDIDATES):
        try:
            prediction = chaos_x_v2.calculate(
                features=features,

                predictions=predictions,

                league=fixture["league"],

                state=chaos_state,
            )

            if prediction["engine"] != "CHAOS X":
                raise ValueError(
                    "CHAOS identity mismatch"
                )

            if not check_prediction(
                prediction
            ):
                raise ValueError(
                    "Invalid CHAOS prediction"
                )

            predictions["CHAOS X"] = (
                prediction
            )

        except Exception as error:
            errors["CHAOS X"] = str(error)

    else:
        errors["CHAOS X"] = (
            "INCOMPLETE_BASE_ENGINES"
        )

    return predictions, errors


def paired_records(
    champion,
    challenger,
):
    old = {
        row["match_id"]: row
        for row in champion
    }

    new = {
        row["match_id"]: row
        for row in challenger
    }

    common = sorted(
        set(old) & set(new)
    )

    pairs = [
        (old[key], new[key])
        for key in common
        if old[key]["actual_score"]
        == new[key]["actual_score"]
    ]

    return (
        [a for a, b in pairs],
        [b for a, b in pairs],
    )


def build_comparison(
    champion,
    challenger,
    validation_start,
):
    old, new = paired_records(
        champion,
        challenger,
    )

    old_validation = [
        row for row in old
        if row["date"] >= validation_start
    ]

    new_validation = [
        row for row in new
        if row["date"] >= validation_start
    ]

    comparison = compare_models(
        old_validation,
        new_validation,
    )

    fallback_count = sum(
        row["fallback_used"]
        for row in new
    )

    return {
        "common_matches": len(old),

        "validation_matches":
            len(old_validation),

        "fallback_matches":
            fallback_count,

        "v1": summarize_records(
            old
        ),

        "v2": summarize_records(
            new
        ),

        "goal_category_comparison":
            compare_goal_categories(
                old,
                new,
            ),

        "validation": {
            "v1": summarize_records(
                old_validation
            ),

            "v2": summarize_records(
                new_validation
            ),

            "comparison": comparison,
        },

        "review_required": True,

        "automatic_promotion": False,
    }


def run_tournament(
    history,
    min_history=MIN_HISTORY,
    max_matches=None,
):
    ordered = sorted(
        history,
        key=lambda row: (
            row["date"],
            row["id"],
        ),
    )

    groups = defaultdict(list)

    for row in ordered:
        groups[row["date"]].append(
            row
        )

    dates = sorted(groups)

    if not dates:
        return {
            "status": "NO_HISTORY",
            "automatic_promotion": False,
        }

    validation_start = dates[
        int(len(dates) * 0.8)
    ]

    past_by_league = defaultdict(list)

    chaos_state = chaos_x_v2.new_state()

    champion_records = {
        engine: []
        for engine in ENGINES
    }

    challenger_records = {
        engine: []
        for engine in ENGINES
    }

    errors = []

    tested = 0

    skipped = 0

    complete = 0

    stop = False

    for day in dates:
        daily_learning = []

        for match in groups[day]:
            league = match["league"]

            past = past_by_league[
                league
            ]

            if len(past) < min_history:
                skipped += 1
                continue

            if (
                max_matches is not None
                and tested >= max_matches
            ):
                stop = True
                break

            tested += 1

            actual = (
                match["home_goals"],
                match["away_goals"],
            )

            fixture = {
                **match,

                "home_goals": None,

                "away_goals": None,

                "status": "SCHEDULED",
            }

            try:
                current = run_match(
                    past,
                    fixture,
                )

                features = current[
                    "features"
                ]

                champions = current[
                    "predictions"
                ]

                candidates, failures = (
                    candidate_predictions(
                        features,
                        past,
                        fixture,
                        chaos_state,
                    )
                )

                for engine, error in (
                    current["errors"].items()
                ):
                    errors.append({
                        "match_id":
                            match["id"],

                        "engine": engine,

                        "version": "V1",

                        "error": error,
                    })

                for engine, error in (
                    failures.items()
                ):
                    errors.append({
                        "match_id":
                            match["id"],

                        "engine": engine,

                        "version": "V2",

                        "error": error,
                    })

                for engine in ENGINES:
                    if engine not in champions:
                        continue

                    if engine not in candidates:
                        continue

                    champion_records[
                        engine
                    ].append(
                        make_record(
                            champions[engine],
                            match,
                            actual,
                        )
                    )

                    challenger_records[
                        engine
                    ].append(
                        make_record(
                            candidates[engine],
                            match,
                            actual,
                        )
                    )

                if (
                    len(champions) == len(ENGINES)
                    and len(candidates) == len(ENGINES)
                ):
                    complete += 1

                if all(
                    engine in candidates
                    for engine in CANDIDATES
                ):
                    profile = (
                        chaos_x_v2.fixture_profile(
                            features
                        )
                    )

                    daily_learning.append({
                        "predictions":
                            candidates,

                        "actual": actual,

                        "league": league,

                        "profile": profile,
                    })

            except Exception as error:
                errors.append({
                    "match_id": match["id"],

                    "error": str(error),
                })

        # Learning occurs only after every
        # prediction for this date is finished.

        for record in daily_learning:
            chaos_x_v2.update_state(
                chaos_state,

                record["predictions"],

                record["actual"],

                record["league"],

                record["profile"],
            )

        for match in groups[day]:
            past_by_league[
                match["league"]
            ].append(match)

        if stop:
            break

    comparisons = {}

    for engine in ENGINES:
        comparisons[engine] = (
            build_comparison(
                champion_records[engine],
                challenger_records[engine],
                validation_start,
            )
        )

    return {
        "center":
            "OLYMPUS ENGINE TOURNAMENT",

        "version": VERSION,

        "generated_at": datetime.now(
            timezone.utc
        ).isoformat(),

        "status": (
            "INSUFFICIENT_HISTORY"
            if not tested
            else "WARNING"
            if errors
            else "TEST_COMPLETED"
        ),

        "history_matches": len(history),

        "tested_matches": tested,

        "warmup_skipped": skipped,

        "complete_matches": complete,

        "engine_count": 12,

        "validation_start":
            validation_start,

        "engines": comparisons,

        "chaos_learning": {
            "learned_matches":
                chaos_state["learned_matches"],

            "chronological": True,

            "same_day_learning_blocked": True,
        },

        "errors": errors[:200],

        "error_count": len(errors),

        "archive_modified": False,

        "automatic_promotion": False,

        "production_ready": False,
    }


if __name__ == "__main__":
    data = load_data()

    result = run_tournament(
        data["history"]
    )

    print(
        json.dumps(
            result,
            ensure_ascii=False,
            indent=2,
            allow_nan=False,
        )
    )
