
"""OLYMPUS LAB 2.0 - Engine independence audit."""

from datetime import datetime, timezone
from itertools import combinations
from statistics import mean
import math

from .config import ENGINES, GOAL_LINES


VERSION = "1.0.0"


def correlation(xs, ys):
    if len(xs) != len(ys) or len(xs) < 2:
        return None

    mx = mean(xs)
    my = mean(ys)

    dx = [x - mx for x in xs]
    dy = [y - my for y in ys]

    denominator = math.sqrt(
        sum(x * x for x in dx)
        * sum(y * y for y in dy)
    )

    if denominator == 0:
        return None

    value = sum(
        x * y for x, y in zip(dx, dy)
    ) / denominator

    return round(
        max(-1.0, min(1.0, value)), 6
    )


def valid_prediction(prediction):
    if not isinstance(prediction, dict):
        return False

    try:
        score = prediction["score"]

        if len(score) != 2:
            return False

        if not all(
            type(v) is int and v >= 0
            for v in score
        ):
            return False

        values = [
            float(prediction["probabilities"][str(line)])
            for line in GOAL_LINES
        ]

        return (
            all(
                math.isfinite(v) and 0 <= v <= 1
                for v in values
            )
            and all(
                a >= b
                for a, b in zip(values, values[1:])
            )
        )

    except (KeyError, TypeError, ValueError):
        return False


def build_independence(arena, top_lists=None):
    source = arena.get("upcoming_matches", [])

    matches = [
        row for row in source
        if all(
            valid_prediction(
                row.get("engines", {}).get(engine)
            )
            for engine in ENGINES
        )
    ]

    count = len(matches)

    report = {
        "center": "MOTOR BAGIMSIZLIK MERKEZI",
        "version": VERSION,
        "generated_at": datetime.now(
            timezone.utc
        ).isoformat(),
        "total_matches": len(source),
        "checked_matches": count,
        "excluded_matches": len(source) - count,
        "engine_count": len(ENGINES),
        "status": "OK" if count else "NO_DATA",
        "score_agreement": {},
        "goal_categories": {},
        "engine_pairs": [],
        "top_overlap": [],
        "warnings": [],
    }

    if not count:
        return report

    unanimous = 0
    different = 0

    for row in matches:
        scores = {
            tuple(row["engines"][engine]["score"])
            for engine in ENGINES
        }

        if len(scores) == 1:
            unanimous += 1
        else:
            different += 1

    report["score_agreement"] = {
        "all_same": unanimous,
        "different": different,
        "agreement_rate": round(
            100 * unanimous / count, 2
        ),
    }

    for line in GOAL_LINES:
        key = str(line)
        spreads = []

        for row in matches:
            values = [
                float(
                    row["engines"][engine]
                    ["probabilities"][key]
                )
                for engine in ENGINES
            ]

            spreads.append(
                max(values) - min(values)
            )

        report["goal_categories"][key] = {
            "matches": count,
            "average_spread": round(
                mean(spreads) * 100, 4
            ),
            "maximum_spread": round(
                max(spreads) * 100, 4
            ),
            "zero_spread_matches": sum(
                value <= 1e-12
                for value in spreads
            ),
        }

    for first, second in combinations(ENGINES, 2):
        pair = {
            "first_engine": first,
            "second_engine": second,
            "matches": count,
            "same_scores": 0,
            "score_agreement_rate": 0,
            "identical_probabilities": 0,
            "goal_correlations": {},
            "average_probability_difference": {},
        }

        for row in matches:
            a = row["engines"][first]
            b = row["engines"][second]

            if tuple(a["score"]) == tuple(b["score"]):
                pair["same_scores"] += 1

            if all(
                abs(
                    a["probabilities"][str(line)]
                    - b["probabilities"][str(line)]
                ) <= 1e-12
                for line in GOAL_LINES
            ):
                pair["identical_probabilities"] += 1

        pair["score_agreement_rate"] = round(
            100 * pair["same_scores"] / count, 2
        )

        for line in GOAL_LINES:
            key = str(line)

            xs = [
                float(
                    row["engines"][first]
                    ["probabilities"][key]
                )
                for row in matches
            ]

            ys = [
                float(
                    row["engines"][second]
                    ["probabilities"][key]
                )
                for row in matches
            ]

            value = correlation(xs, ys)

            pair["goal_correlations"][key] = value

            pair["average_probability_difference"][key] = (
                round(
                    mean(
                        abs(x - y)
                        for x, y in zip(xs, ys)
                    ) * 100,
                    4,
                )
            )

            if (
                value is not None
                and value >= 0.97
                and first != "CHAOS X"
                and second != "CHAOS X"
            ):
                report["warnings"].append({
                    "type": "HIGH_CORRELATION",
                    "first_engine": first,
                    "second_engine": second,
                    "line": key,
                    "correlation": value,
                })

        report["engine_pairs"].append(pair)

    if top_lists:
        for first, second in combinations(ENGINES, 2):
            for name in (
                "TOP5",
                "TOP10",
                "TOP20",
                "TOP20_MIX",
                "BANKO2",
            ):
                first_rows = (
                    top_lists.get(first, {})
                    .get(name, {})
                    .get("predictions", [])
                )

                second_rows = (
                    top_lists.get(second, {})
                    .get(name, {})
                    .get("predictions", [])
                )

                a = {
                    row["match_id"]
                    for row in first_rows
                    if "match_id" in row
                }

                b = {
                    row["match_id"]
                    for row in second_rows
                    if "match_id" in row
                }

                union = a | b
                common = a & b

                report["top_overlap"].append({
                    "first_engine": first,
                    "second_engine": second,
                    "list": name,
                    "first_count": len(a),
                    "second_count": len(b),
                    "common_matches": len(common),
                    "overlap_rate": (
                        round(
                            100 * len(common) / len(union),
                            2,
                        )
                        if union else None
                    ),
                })

    report["status"] = (
        "REVIEW_REQUIRED"
        if report["warnings"]
        else "OK"
    )

    return report
