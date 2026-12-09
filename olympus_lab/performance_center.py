
"""OLYMPUS LAB 2.0 - Professional performance center."""

from collections import defaultdict
from datetime import datetime, timedelta
import math

from .config import (
    ENGINES,
    GOAL_LINES,
    TOP_LISTS,
    TIMEZONE,
)

from .performance import calculate_metrics


VERSION = "1.0.0"


def new_counter():
    return {
        "correct": 0,
        "wrong": 0,
        "pending": 0,
    }


def add_result(counter, status):
    if status == "DOGRU":
        counter["correct"] += 1
    elif status == "YANLIS":
        counter["wrong"] += 1
    else:
        counter["pending"] += 1


def finalize(counter):
    correct = counter["correct"]
    wrong = counter["wrong"]
    pending = counter["pending"]

    completed = correct + wrong

    return {
        "total": completed + pending,
        "completed": completed,
        "correct": correct,
        "wrong": wrong,
        "pending": pending,
        "accuracy": (
            round(100 * correct / completed, 2)
            if completed else None
        ),
    }


def date_filter(value, start=None, end=None):
    if not isinstance(value, str):
        return False

    day = value[:10]

    return (
        (start is None or day >= start)
        and
        (end is None or day <= end)
    )


def build_period(records, top_groups):
    score = new_counter()

    goals = {
        str(line): new_counter()
        for line in GOAL_LINES
    }

    top = {
        name: new_counter()
        for name in TOP_LISTS
    }

    top_versions = defaultdict(int)

    for record in records:
        status = record.get("status")

        if status != "TAMAMLANDI":
            add_result(score, "BEKLIYOR")
        else:
            correct = (
                record.get("score")
                == record.get("actual_score")
            )

            add_result(
                score,
                "DOGRU" if correct else "YANLIS",
            )

        results = record.get(
            "goal_results", {}
        )

        for line in GOAL_LINES:
            key = str(line)

            add_result(
                goals[key],
                results.get(key, "BEKLIYOR"),
            )

    seen_top = set()

    for group in top_groups:
        name = group.get("list_name")

        if name not in top:
            continue

        top_versions[name] += 1

        results = {
            (
                row.get("match_id"),
                str(row.get("line")),
            ): row.get("result")
            for row in group.get("results", [])
        }

        for row in group.get("predictions", []):
            match_id = row.get("match_id")
            line = str(row.get("line"))

            key = (name, match_id, line)

            if key in seen_top:
                continue

            seen_top.add(key)

            add_result(
                top[name],
                results.get(
                    (match_id, line),
                    "BEKLIYOR",
                ),
            )

    metrics = calculate_metrics(records)

    return {
        "prediction_count": len(records),
        "score": finalize(score),
        "goal_outcomes": {
            key: finalize(value)
            for key, value in goals.items()
        },
        "top_lists": {
            name: {
                **finalize(value),
                "versions": top_versions[name],
            }
            for name, value in top.items()
        },
        "brier": metrics.get("brier"),
        "mean_goal_error": metrics.get(
            "mean_goal_error"
        ),
        "goal_outcome_scope": (
            "ALL_ARCHIVED_MATCHES"
        ),
    }


def build_performance_center(
    archive,
    top_history=None,
    now=None,
):
    now = now or datetime.now(TIMEZONE)
    now = now.astimezone(TIMEZONE)

    today = now.date()

    week_start = today - timedelta(
        days=today.weekday()
    )

    month_start = today.replace(day=1)

    end = today.isoformat()

    periods = {
        "daily": (end, end),
        "weekly": (
            week_start.isoformat(), end
        ),
        "monthly": (
            month_start.isoformat(), end
        ),
        "all_time": (None, None),
    }

    top_history = top_history or {}

    output = {
        "center": "OLYMPUS PERFORMANCE CENTER",
        "version": VERSION,
        "generated_at": now.isoformat(),
        "engines": {},
        "rankings": {},
        "periods": {
            name: {
                "start_date": dates[0],
                "end_date": dates[1],
            }
            for name, dates in periods.items()
        },
        "read_only": True,
    }

    for engine in ENGINES:
        records = [
            row for row in archive.values()
            if row.get("engine") == engine
        ]

        groups = [
            group
            for group in top_history.values()
            if group.get("engine") == engine
        ]

        engine_data = {
            "periods": {},
            "daily_history": {},
            "league_performance": {},
        }

        for name, dates in periods.items():
            start, finish = dates

            selected = [
                row for row in records
                if date_filter(
                    row.get("date"),
                    start,
                    finish,
                )
            ]

            selected_top = [
                group for group in groups
                if date_filter(
                    group.get("created_at"),
                    start,
                    finish,
                )
            ]

            engine_data["periods"][name] = (
                build_period(
                    selected,
                    selected_top,
                )
            )

        daily = defaultdict(list)
        leagues = defaultdict(list)
        daily_top = defaultdict(list)

        for row in records:
            day = row.get("date")

            if day:
                daily[day[:10]].append(row)

            league = row.get(
                "league", "UNKNOWN"
            )

            leagues[league].append(row)

        for group in groups:
            created = group.get("created_at")

            if created:
                try:
                    day = datetime.fromisoformat(
                        created
                    ).astimezone(
                        TIMEZONE
                    ).date().isoformat()

                    daily_top[day].append(group)

                except (ValueError, TypeError):
                    continue

        all_days = set(daily) | set(daily_top)

        for day in sorted(all_days):
            engine_data["daily_history"][day] = (
                build_period(
                    daily.get(day, []),
                    daily_top.get(day, []),
                )
            )

        for league, rows in sorted(
            leagues.items()
        ):
            engine_data["league_performance"][
                league
            ] = build_period(rows, [])

        output["engines"][engine] = engine_data

    for name, dates in periods.items():
        start, finish = dates

        common_sets = []

        for engine in ENGINES:
            common_sets.append({
                row["match_id"]
                for row in archive.values()
                if row.get("engine") == engine
                and row.get("status")
                == "TAMAMLANDI"
                and date_filter(
                    row.get("date"),
                    start,
                    finish,
                )
            })

        common = set.intersection(
            *common_sets
        ) if common_sets else set()

        ranking = []

        for engine in ENGINES:
            rows = [
                row for row in archive.values()
                if row.get("engine") == engine
                and row.get("match_id") in common
                and row.get("status")
                == "TAMAMLANDI"
            ]

            metrics = calculate_metrics(rows)
            brier = metrics.get("brier")

            if (
                brier is None
                or not math.isfinite(brier)
            ):
                continue

            ranking.append({
                "engine": engine,
                "matches": len(rows),
                "brier": brier,
                "score_accuracy": metrics.get(
                    "score_accuracy"
                ),
            })

        ranking.sort(
            key=lambda row: (
                row["brier"],
                row["engine"],
            )
        )

        previous = None
        rank = 0

        for position, row in enumerate(
            ranking, 1
        ):
            if row["brier"] != previous:
                rank = position

            row["rank"] = rank
            previous = row["brier"]

        output["rankings"][name] = {
            "common_matches": len(common),
            "ranking": ranking,
            "status": (
                "AVAILABLE"
                if common
                else "WAITING_FOR_RESULTS"
            ),
        }

    return output
