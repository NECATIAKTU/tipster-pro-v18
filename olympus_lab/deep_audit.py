
"""OLYMPUS LAB 2.0 - Deep data coverage audit."""

import math

from collections import Counter, defaultdict
from datetime import datetime, timezone
from statistics import mean

from .config import ENGINES


VERSION = "1.0.0"

DEEP_FIELDS = (
    "goalkeeper",
    "injuries",
    "striker",
    "motivation",
)


def percentage(count, total):
    return round(
        100 * count / total, 2
    ) if total else None


def valid_number(value):
    return (
        type(value) in (int, float)
        and math.isfinite(value)
        and value >= 0
    )


def new_bucket():
    return {
        "matches": 0,
        "xg_available": 0,
        "xg_used": 0,
        "xg_missing": 0,
        "xg_stale": 0,
        "xg_low_sample": 0,
        "weights": [],
        "ages": [],
        "samples": [],
        "deep_fields": {
            field: 0
            for field in DEEP_FIELDS
        },
    }


def finalize(bucket):
    total = bucket["matches"]

    weights = bucket.pop("weights")
    ages = bucket.pop("ages")
    samples = bucket.pop("samples")

    bucket["xg_coverage"] = percentage(
        bucket["xg_available"], total
    )

    bucket["xg_usage_rate"] = percentage(
        bucket["xg_used"], total
    )

    bucket["average_effective_weight"] = (
        round(mean(weights), 6)
        if weights else None
    )

    bucket["average_data_age_days"] = (
        round(mean(ages), 2)
        if ages else None
    )

    bucket["average_sample"] = (
        round(mean(samples), 2)
        if samples else None
    )

    bucket["deep_field_coverage"] = {
        field: percentage(count, total)
        for field, count
        in bucket["deep_fields"].items()
    }

    return bucket


def build_deep_audit(results):
    matches = results.get("matches", [])

    global_bucket = new_bucket()

    leagues = defaultdict(new_bucket)

    source_statuses = Counter()
    missing_reasons = Counter()

    engine_stats = {
        engine: {
            "predictions": 0,
            "xg_used": 0,
            "xg_not_used": 0,
            "weights": [],
        }
        for engine in ENGINES
    }

    unavailable_matches = []
    used_matches = []
    observed_source_counts = []

    for row in matches:
        fixture = row.get("match", {})
        features = row.get("features", {})
        predictions = row.get("predictions", {})

        external = features.get(
            "external_data", {}
        )

        league = fixture.get(
            "league", "UNKNOWN"
        )

        warnings = features.get(
            "warnings", []
        )

        source_status = external.get(
            "source_status", "UNKNOWN"
        )

        source_statuses[source_status] += 1

        source_count = external.get(
            "source_matches"
        )

        if valid_number(source_count):
            observed_source_counts.append(
                source_count
            )

        available = bool(
            external.get("xg_available")
            and external.get("home_xg")
            and external.get("away_xg")
        )

        athena = predictions.get(
            "ATHENA X", {}
        ).get("diagnostics", {})

        weight = athena.get(
            "xg_weight", 0
        )

        used = bool(
            athena.get("xg_connected")
            and valid_number(weight)
            and 0 < weight <= 1
        )

        age = athena.get(
            "xg_age_days",
            external.get("max_age_days"),
        )

        sample = athena.get("xg_sample")

        for bucket in (
            global_bucket,
            leagues[league],
        ):
            bucket["matches"] += 1

            if available:
                bucket["xg_available"] += 1
            else:
                bucket["xg_missing"] += 1

            if used:
                bucket["xg_used"] += 1
                bucket["weights"].append(
                    weight
                )

            if valid_number(age):
                bucket["ages"].append(age)

            if valid_number(sample):
                bucket["samples"].append(
                    sample
                )

            if "XG_STALE" in warnings:
                bucket["xg_stale"] += 1

            if "XG_LOW_SAMPLE" in warnings:
                bucket["xg_low_sample"] += 1

            for field in DEEP_FIELDS:
                value = external.get(field)

                if value is not None:
                    bucket["deep_fields"][
                        field
                    ] += 1

        for engine in ENGINES:
            prediction = predictions.get(
                engine
            )

            if not prediction:
                continue

            stats = engine_stats[engine]
            stats["predictions"] += 1

            diagnostics = prediction.get(
                "diagnostics", {}
            )

            engine_weight = diagnostics.get(
                "xg_weight", 0
            )

            engine_used = (
                diagnostics.get("xg_connected")
                and valid_number(engine_weight)
                and 0 < engine_weight <= 1
            )

            if engine_used:
                stats["xg_used"] += 1
                stats["weights"].append(
                    engine_weight
                )
            else:
                stats["xg_not_used"] += 1

        if used:
            used_matches.append({
                "match_id": fixture.get("id"),
                "league": league,
                "home": fixture.get("home"),
                "away": fixture.get("away"),
                "effective_weight": weight,
                "age_days": age,
                "sample": sample,
                "source": external.get("source"),
            })

        if not used:
            reason = athena.get(
                "xg_status",
                source_status,
            )

            missing_reasons[reason] += 1

            if not available:
                unavailable_matches.append({
                    "match_id": fixture.get("id"),
                    "league": league,
                    "home": fixture.get("home"),
                    "away": fixture.get("away"),
                    "reason": reason,
                })

    for engine, stats in engine_stats.items():
        weights = stats.pop("weights")

        stats["usage_rate"] = percentage(
            stats["xg_used"],
            stats["predictions"],
        )

        stats["average_effective_weight"] = (
            round(mean(weights), 6)
            if weights else None
        )

        stats["xg_connected"] = (
            stats["xg_used"] > 0
        )

    total = global_bucket["matches"]
    used_total = global_bucket["xg_used"]

    if total == 0:
        status = "NO_DATA"
    elif used_total == 0:
        status = "XG_NOT_USED"
    elif used_total < total:
        status = "PARTIAL_COVERAGE"
    else:
        status = "FULL_COVERAGE"

    return {
        "center": "DERIN VERI DENETIM MERKEZI",
        "version": VERSION,
        "generated_at": datetime.now(
            timezone.utc
        ).isoformat(),
        "status": status,
        "source_statuses": dict(
            source_statuses
        ),
        "source_match_count": (
            max(observed_source_counts)
            if observed_source_counts
            else None
        ),
        "global": finalize(global_bucket),
        "engines": engine_stats,
        "leagues": {
            league: finalize(bucket)
            for league, bucket
            in sorted(leagues.items())
        },
        "missing_reasons": dict(
            missing_reasons
        ),
        "used_matches": used_matches,
        "unavailable_matches": (
            unavailable_matches
        ),
        "read_only": True,
    }
