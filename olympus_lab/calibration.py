"""OLYMPUS LAB - Probability calibration center."""

import math

from .config import ENGINES, GOAL_LINES


def calibration_metrics(records, line):
    buckets = [
        {"n": 0, "probability": 0.0, "hits": 0}
        for _ in range(10)
    ]

    for record in records:
        p = float(
            record["probabilities"][str(line)]
        )

        if not math.isfinite(p) or not 0 <= p <= 1:
            raise ValueError("Invalid probability")

        outcome = int(
            sum(record["actual_score"]) > line
        )

        index = min(int(p * 10), 9)

        bucket = buckets[index]
        bucket["n"] += 1
        bucket["probability"] += p
        bucket["hits"] += outcome

    total = sum(b["n"] for b in buckets)

    rows = []
    weighted_error = 0.0

    for index, bucket in enumerate(buckets):
        n = bucket["n"]

        if not n:
            continue

        predicted = bucket["probability"] / n
        observed = bucket["hits"] / n
        gap = observed - predicted

        weighted_error += n * abs(gap)

        rows.append({
            "range": (
                f"{index * 10}-{(index + 1) * 10}%"
            ),
            "matches": n,
            "predicted": round(predicted * 100, 2),
            "observed": round(observed * 100, 2),
            "gap": round(gap * 100, 2),
            "status": (
                "LOW_SAMPLE" if n < 30
                else "OVERCONFIDENT" if gap < -0.05
                else "UNDERCONFIDENT" if gap > 0.05
                else "BALANCED"
            ),
        })

    return {
        "matches": total,
        "calibration_error": (
            round(weighted_error / total, 6)
            if total else None
        ),
        "buckets": rows,
    }


def build_calibration(
    archive,
    start_date=None,
    end_date=None,
):
    completed = [
        record
        for record in archive.values()
        if record.get("status") == "TAMAMLANDI"
        and (
            not start_date
            or record["date"] >= start_date
        )
        and (
            not end_date
            or record["date"] <= end_date
        )
    ]

    engines = {}

    for engine in ENGINES:
        records = [
            r for r in completed
            if r["engine"] == engine
        ]

        leagues = sorted({
            r["league"] for r in records
        })

        engines[engine] = {
            "matches": len(records),
            "global": {
                str(line): calibration_metrics(
                    records, line
                )
                for line in GOAL_LINES
            },
            "leagues": {
                league: {
                    str(line): calibration_metrics(
                        [
                            r for r in records
                            if r["league"] == league
                        ],
                        line,
                    )
                    for line in GOAL_LINES
                }
                for league in leagues
            },
        }

    return {
        "start_date": start_date,
        "end_date": end_date,
        "completed_predictions": len(completed),
        "status": (
            "ACTIVE" if completed
            else "WAITING_FOR_RESULTS"
        ),
        "engines": engines,
    }
